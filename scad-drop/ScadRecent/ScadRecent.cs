// SCAD recent-files helper.
// DualList.cs is adapted from ShotTool (MIT, copyright (c) 2026 akork).
using System;
using System.Collections;
using System.Collections.Generic;
using System.Collections.Specialized;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using System.Windows.Automation;
using Microsoft.VisualBasic.FileIO;
using DualListUi;

namespace ScadRecent
{
    sealed class FileItem
    {
        public string Path;
        public string Name;
        public double Mtime;
        public string Contact;
        public string Preview;
        public string Gallery;
        public string Error;
        public string Family;   // opaque id shared by name_v1.scad, name_v2.scad ... (empty: unknown)
        public int Version;
        public int Others;      // older versions folded into this row
    }

    sealed class EscapeHook : IDisposable
    {
        const int WH_KEYBOARD_LL = 13;
        const int WM_KEYDOWN = 0x0100;
        const int WM_SYSKEYDOWN = 0x0104;
        const int VK_ESCAPE = 0x1B;
        delegate IntPtr LowLevelKeyboardProc(int nCode, IntPtr wParam, IntPtr lParam);
        [DllImport("user32.dll")]
        static extern IntPtr SetWindowsHookEx(int idHook, LowLevelKeyboardProc callback, IntPtr module, uint threadId);
        [DllImport("user32.dll")]
        static extern bool UnhookWindowsHookEx(IntPtr hook);
        [DllImport("user32.dll")]
        static extern IntPtr CallNextHookEx(IntPtr hook, int nCode, IntPtr wParam, IntPtr lParam);
        [DllImport("kernel32.dll")]
        static extern IntPtr GetModuleHandle(string name);
        readonly LowLevelKeyboardProc callback;
        readonly Action onEscape;
        IntPtr hook;

        public EscapeHook(Action onEscape)
        {
            this.onEscape = onEscape;
            callback = Callback;
            hook = SetWindowsHookEx(WH_KEYBOARD_LL, callback, GetModuleHandle(null), 0);
        }

        IntPtr Callback(int nCode, IntPtr wParam, IntPtr lParam)
        {
            if (nCode >= 0 && (wParam == (IntPtr)WM_KEYDOWN || wParam == (IntPtr)WM_SYSKEYDOWN) &&
                Marshal.ReadInt32(lParam) == VK_ESCAPE)
            {
                onEscape();
                return (IntPtr)1;
            }
            return CallNextHookEx(hook, nCode, wParam, lParam);
        }

        public void Dispose()
        {
            if (hook != IntPtr.Zero) { UnhookWindowsHookEx(hook); hook = IntPtr.Zero; }
        }
    }

    static class DpiNative
    {
        [DllImport("user32.dll")]
        public static extern bool SetProcessDPIAware();
        [DllImport("user32.dll")]
        public static extern bool SetProcessDpiAwarenessContext(IntPtr value);
    }

    /// <summary>Слоистое окно-превью: картинка кладётся в DIB-секцию и композитится DWM целиком.</summary>
    sealed class PreviewPopup : Form
    {
        [StructLayout(LayoutKind.Sequential)]
        struct POINT
        {
            public int X;
            public int Y;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct SIZE
        {
            public int cx;
            public int cy;
        }

        [StructLayout(LayoutKind.Sequential, Pack = 1)]
        struct BLENDFUNCTION
        {
            public byte BlendOp;
            public byte BlendFlags;
            public byte SourceConstantAlpha;
            public byte AlphaFormat;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct BITMAPINFOHEADER
        {
            public uint biSize;
            public int biWidth;
            public int biHeight;
            public ushort biPlanes;
            public ushort biBitCount;
            public uint biCompression;
            public uint biSizeImage;
            public int biXPelsPerMeter;
            public int biYPelsPerMeter;
            public uint biClrUsed;
            public uint biClrImportant;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct BITMAPINFO
        {
            public BITMAPINFOHEADER bmiHeader;
            public uint bmiColors;
        }

        [DllImport("user32.dll")]
        static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

        [DllImport("user32.dll")]
        static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);

        [DllImport("user32.dll")]
        static extern IntPtr GetDC(IntPtr hWnd);

        [DllImport("user32.dll")]
        static extern int ReleaseDC(IntPtr hWnd, IntPtr hDC);

        [DllImport("user32.dll")]
        static extern bool UpdateLayeredWindow(IntPtr hwnd, IntPtr hdcDst, ref POINT pptDst, ref SIZE psize,
            IntPtr hdcSrc, ref POINT pptSrc, int crKey, ref BLENDFUNCTION pblend, int dwFlags);

        [DllImport("gdi32.dll")]
        static extern IntPtr CreateCompatibleDC(IntPtr hdc);

        [DllImport("gdi32.dll")]
        static extern bool DeleteDC(IntPtr hdc);

        [DllImport("gdi32.dll")]
        static extern IntPtr SelectObject(IntPtr hdc, IntPtr h);

        [DllImport("gdi32.dll")]
        static extern bool DeleteObject(IntPtr hObject);

        [DllImport("gdi32.dll")]
        static extern IntPtr CreateDIBSection(IntPtr hdc, ref BITMAPINFO pbmi, uint usage, out IntPtr ppvBits, IntPtr hSection, uint offset);

        [DllImport("kernel32.dll", EntryPoint = "RtlMoveMemory")]
        static extern void CopyMemory(IntPtr dest, IntPtr src, UIntPtr count);

        const int SW_SHOWNOACTIVATE = 4;
        static readonly IntPtr HWND_TOPMOST = new IntPtr(-1);
        const uint SWP_NOACTIVATE = 0x0010;
        const uint SWP_SHOWWINDOW = 0x0040;
        const int SW_HIDE = 0;
        const int ULW_ALPHA = 2;
        const byte AC_SRC_OVER = 0;
        const byte AC_SRC_ALPHA = 1;

        public PreviewPopup()
        {
            StartPosition = FormStartPosition.Manual;
            ShowInTaskbar = false;
            FormBorderStyle = FormBorderStyle.None;
        }

        protected override bool ShowWithoutActivation { get { return true; } }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.ExStyle |= 0x00080000;   // WS_EX_LAYERED
                cp.ExStyle |= 0x08000000;   // WS_EX_NOACTIVATE
                cp.ExStyle |= 0x00000080;   // WS_EX_TOOLWINDOW
                return cp;
            }
        }

        public void ShowBitmap(Bitmap bmp)
        {
            IntPtr hDib = IntPtr.Zero;
            IntPtr hdcMem = IntPtr.Zero;
            IntPtr hdcScreen = IntPtr.Zero;
            System.Drawing.Imaging.BitmapData data = null;
            try
            {
                data = bmp.LockBits(new Rectangle(0, 0, bmp.Width, bmp.Height),
                    System.Drawing.Imaging.ImageLockMode.ReadOnly,
                    System.Drawing.Imaging.PixelFormat.Format32bppArgb);

                BITMAPINFO bmi = new BITMAPINFO();
                bmi.bmiHeader.biSize = (uint)Marshal.SizeOf(typeof(BITMAPINFOHEADER));
                bmi.bmiHeader.biWidth = bmp.Width;
                bmi.bmiHeader.biHeight = -bmp.Height;
                bmi.bmiHeader.biPlanes = 1;
                bmi.bmiHeader.biBitCount = 32;
                bmi.bmiHeader.biCompression = 0;

                IntPtr bits;
                hDib = CreateDIBSection(IntPtr.Zero, ref bmi, 0, out bits, IntPtr.Zero, 0);
                if (hDib == IntPtr.Zero) { return; }

                int bytes = Math.Abs(data.Stride) * bmp.Height;
                CopyMemory(bits, data.Scan0, (UIntPtr)(uint)bytes);

                hdcScreen = GetDC(IntPtr.Zero);
                hdcMem = CreateCompatibleDC(hdcScreen);
                IntPtr old = SelectObject(hdcMem, hDib);

                Rectangle area = Screen.FromPoint(Cursor.Position).WorkingArea;
                POINT ptDst;
                ptDst.X = area.Left + (area.Width - bmp.Width) / 2;
                ptDst.Y = area.Top + (int)(area.Height * 0.06);
                SIZE size;
                size.cx = bmp.Width;
                size.cy = bmp.Height;
                POINT ptSrc;
                ptSrc.X = 0;
                ptSrc.Y = 0;
                BLENDFUNCTION blend;
                blend.BlendOp = AC_SRC_OVER;
                blend.BlendFlags = 0;
                blend.SourceConstantAlpha = 255;
                blend.AlphaFormat = AC_SRC_ALPHA;

                bool ok = UpdateLayeredWindow(Handle, hdcScreen, ref ptDst, ref size, hdcMem, ref ptSrc, 0, ref blend, ULW_ALPHA);

                SelectObject(hdcMem, old);
                if (ok)
                {
                    SetWindowPos(Handle, HWND_TOPMOST, ptDst.X, ptDst.Y, size.cx, size.cy, SWP_NOACTIVATE | SWP_SHOWWINDOW);
                    ShowWindow(Handle, SW_SHOWNOACTIVATE);
                }
                
            }
            catch { }
            finally
            {
                if (data != null) bmp.UnlockBits(data);
                if (hdcMem != IntPtr.Zero) DeleteDC(hdcMem);
                if (hDib != IntPtr.Zero) DeleteObject(hDib);
                if (hdcScreen != IntPtr.Zero) ReleaseDC(IntPtr.Zero, hdcScreen);
            }
        }

        public void HideImage()
        {
            if (IsHandleCreated) ShowWindow(Handle, SW_HIDE);
        }
    }
    sealed class RecentForm : Form
    {
        [StructLayout(LayoutKind.Sequential)]
        struct POINT
        {
            public int X, Y;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct RECT
        {
            public int Left, Top, Right, Bottom;
            public bool Contains(Point p) { return p.X >= Left && p.X < Right && p.Y >= Top && p.Y < Bottom; }
        }

        [DllImport("user32.dll")]
        static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
        [DllImport("user32.dll")]
        static extern bool GetCursorPos(out POINT point);
        [DllImport("user32.dll")]
        static extern short GetAsyncKeyState(int vKey);

        static readonly bool TraceEnabled = File.Exists(Path.Combine(Path.GetTempPath(), "scad-open.enable"));

        static void OpenTrace(string text)
        {
            if (!TraceEnabled) return;
            try { File.AppendAllText(Path.Combine(Path.GetTempPath(), "scad-open.log"), DateTime.Now.ToString("HH:mm:ss.fff") + " " + text + Environment.NewLine); }
            catch { }
        }

        internal static void WarmJit()
        {
            OpenTrace("JIT warm start");
            Type[] types = { typeof(RecentForm), typeof(DualListControl), typeof(PreviewPopup), typeof(TouchpadRaw), typeof(EscapeHook) };
            foreach (Type type in types)
            {
                try
                {
                    foreach (ConstructorInfo ctor in type.GetConstructors(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic))
                    {
                        try { RuntimeHelpers.PrepareMethod(ctor.MethodHandle); } catch { }
                    }
                    foreach (MethodInfo method in type.GetMethods(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.DeclaredOnly))
                    {
                        if (method.IsAbstract || method.ContainsGenericParameters) continue;
                        try { RuntimeHelpers.PrepareMethod(method.MethodHandle); } catch { }
                    }
                }
                catch { }
            }
            OpenTrace("JIT warm end");
        }

        [DllImport("user32.dll")]
        static extern bool SetForegroundWindow(IntPtr hWnd);
        [DllImport("user32.dll")]
        static extern bool ShowWindow(IntPtr hWnd, int cmd);
        [DllImport("user32.dll")]
        static extern bool IsIconic(IntPtr hWnd);
        [DllImport("user32.dll")]
        static extern bool IsWindowVisible(IntPtr hWnd);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern int GetClassName(IntPtr hWnd, StringBuilder name, int count);
        delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
        [DllImport("user32.dll")]
        static extern bool EnumWindows(EnumWindowsProc callback, IntPtr lParam);

        readonly string root;
        readonly string[] roots;
        readonly string indexPath;
        readonly string backend;
        string restoreData;
        string restoreMeta;
        string restorePath;
        readonly DualListControl list;
        readonly PreviewPopup preview = new PreviewPopup();
        readonly TouchpadRaw touchpad;
        readonly EscapeHook escapeHook;
        readonly System.Windows.Forms.Timer outsideWatch = new System.Windows.Forms.Timer();
        readonly Dictionary<string, string> previewPaths = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        readonly Dictionary<string, string> renderErrors = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        readonly Dictionary<string, string> versionBadges = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        readonly Dictionary<string, Bitmap> previewCache = new Dictionary<string, Bitmap>(StringComparer.OrdinalIgnoreCase);
        readonly HashSet<string> previewsLoading = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        readonly object previewCacheLock = new object();
        string hoveredPreviewPath;
        int anchorTop;
        int anchorX;
        DateTime suppressOutsideUntil = DateTime.MinValue;

        static readonly string[] HintLines =
        {
            "Свайп двумя пальцами влево удаляет, вправо переименовывает · F1 — все клавиши и жесты",
            "Удержите строку, чтобы выбрать несколько файлов; перетащите файл — колесо действий · F1 — справка",
            "Стрелки и Enter работают без мыши, Delete удаляет с отменой на 5 секунд · F1 — справка"
        };

        public RecentForm(string root, string indexPath, string backend, int anchorTop, int anchorX, int renameIcon = 0, string[] roots = null)
        {
            OpenTrace("form ctor start");
            this.root = root;
            this.roots = roots != null && roots.Length > 0 ? roots : new string[] { root };
            Theme.Load(Path.GetDirectoryName(backend));
            DualListPalette.Accent = Theme.Accent;
            DualListPalette.AccentSoft = Theme.AccentSoft;
            DualListPalette.Surface = Theme.Surface;
            DualListPalette.Text = Theme.Text;
            DualListPalette.Muted = Theme.Muted;
            DualListPalette.Header = Theme.Header;
            DualListPalette.HeaderLine = Theme.HeaderLine;
            DualListPalette.Separator = Theme.Separator;
            DualListPalette.RowAlt = Theme.RowAlt;
            DualListPalette.NumCell = Theme.NumCell;
            DualListPalette.EditRow = Theme.EditRow;
            list = new DualListControl();   // after Theme.Load: the brushes are built from the palette
            this.indexPath = indexPath;
            this.backend = backend;
            string restoreDir = Path.Combine(Path.GetDirectoryName(backend), "scad-variants", "state", "restore-last");
            restoreData = Path.Combine(restoreDir, "file.bin");
            restoreMeta = Path.Combine(restoreDir, "path.txt");
            this.anchorTop = anchorTop;
            this.anchorX = anchorX;
            list.RenameIconIndex = renameIcon;
            Text = "SCAD — последние файлы";
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.Manual;
            AutoScaleMode = AutoScaleMode.None;
            BackColor = Theme.Surface;
            Padding = Padding.Empty;
            KeyPreview = true;
            TopMost = true;
            try { IntPtr previewHandle = preview.Handle; } catch { }

            list.Trace = delegate(string text) { OpenTrace("list " + text); };
            list.LeftHeader = "SCAD";
            list.RightHeader = "STL";
            list.LeftFolder = root;
            list.RightFolder = root;
            list.RowCount = 10;
            list.Hover = ShowPreview;
            list.ErrorFor = GetRenderError;
            list.BadgeFor = GetVersionBadge;
            list.BadgeClick = OpenVersions;
            list.HintText = NextHint();
            list.Open = OpenFile;
            list.Copy = CopyFile;
            list.Reveal = Reveal;
            list.TerminalReveal = TerminalReveal;
            list.Delete = DeleteFile;
            list.DeleteSelected = DeleteSelected;
            list.SwipeDelete = DeleteFile;
            list.SwipeCopy = CopyFileSilent;
            list.Rename = RenameFile;
            list.RenameSuggestions = CollectRenameSuggestions;
            list.AgeFor = AgeLabel;
            list.RestoreLast = RestoreLastFile;
            list.OpenSelected = OpenSelected;
            try
            {
                touchpad = new TouchpadRaw(Path.Combine(Path.GetTempPath(), "ScadRecent-touchpad.log"));
                touchpad.TwoFingerMoved += delegate(int dx) { list.ApplySwipeDelta((int)Math.Round(dx * 0.35)); };
                touchpad.TwoFingerEnded += delegate { list.EndSwipe(); };
                touchpad.Start();
                list.PadButtonDown = delegate { return touchpad.ButtonDown; };
            }
            catch { }
            list.LeftHeaderClick = OpenFolder;
            list.RightHeaderClick = OpenFolder;
            OpenTrace("before LoadData");
            LoadRestoreState();
            Controls.Add(list);
            LoadData();
            OpenTrace("before Measure");
            list.Measure();
            OpenTrace("after Measure");
            ClientSize = list.Size;
            list.Dock = DockStyle.Fill;
            try
            {
                using (var path = Rounded.Rect(0, 0, ClientSize.Width, ClientSize.Height, 18))
                    Region = new Region(path);
            }
            catch { }

            // The library index changes independently; never rebuild the list
            // while the window is open, because SetFiles resets an active swipe.
            escapeHook = new EscapeHook(delegate { if (Visible) BeginInvoke((Action)OnEscape); });

            outsideWatch.Interval = 50;
            outsideWatch.Tick += delegate
            {
                if (!Visible || DateTime.UtcNow < suppressOutsideUntil || list.DragActive) return;
                bool buttonDown = false;
                int[] buttons = { 0x01, 0x02, 0x04, 0x05, 0x06 };
                foreach (int button in buttons)
                    if ((GetAsyncKeyState(button) & 0x8000) != 0) { buttonDown = true; break; }
                RECT wr;
                POINT cursor;
                if (buttonDown && GetWindowRect(Handle, out wr) && GetCursorPos(out cursor) && !wr.Contains(new Point(cursor.X, cursor.Y))) Close();
            };
            outsideWatch.Start();
        }

        /// <summary>Esc closes the help or cancels a rename / pending delete first; otherwise the window.</summary>
        void OnEscape()
        {
            if (!Visible) return;
            if (list.DismissTransient()) return;
            Close();
        }

        protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
        {
            if (list.HandleKey(keyData)) return true;
            if (keyData == Keys.Escape) { OnEscape(); return true; }
            return base.ProcessCmdKey(ref msg, keyData);
        }

        /// <summary>One-time hint under the list: the first three launches, one line each.</summary>
        string NextHint()
        {
            try
            {
                string appRoot = Path.GetDirectoryName(backend);
                int shown = UiSettings.Int(UiSettings.Read(appRoot), "hint_shows", 0);
                if (shown < 0 || shown >= HintLines.Length) return "";
                UiSettings.Set(appRoot, "hint_shows", shown + 1);
                return HintLines[shown];
            }
            catch { return ""; }
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            OpenTrace("OnShown");
            suppressOutsideUntil = DateTime.UtcNow.AddMilliseconds(500);
            var screen = Screen.FromPoint(Cursor.Position).WorkingArea;
            int left = anchorX > 0 ? anchorX - Width / 2 : Cursor.Position.X - Width / 2;
            int top = anchorTop > 0 ? anchorTop - Height - 10 : Cursor.Position.Y - Height - 10;
            if (left < screen.Left) left = screen.Left;
            if (top < screen.Top) top = screen.Top;
            if (left + Width > screen.Right) left = screen.Right - Width;
            if (top + Height > screen.Bottom) top = screen.Bottom - Height;
            Location = new Point(left, top);
            Activate();
            BringToFront();
            try { SetForegroundWindow(Handle); } catch { }
        }

        void OpenFolder()
        {
            try { Process.Start("explorer.exe", "\"" + root + "\""); } catch { }
            Close();
        }

        void LoadData()
        {
            OpenTrace("LoadData start");
            var scad = new List<FileItem>();
            var stl = new List<FileItem>();
            try
            {
                if (File.Exists(indexPath))
                {
                    var json = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(indexPath));
                    scad = ReadItems(json, "scad");
                    stl = ReadItems(json, "stl");
                }
            }
            catch { }
            // The library index can lag behind a deletion; hide entries whose file is gone.
            scad = scad.Where(x => !string.IsNullOrEmpty(x.Path) && File.Exists(x.Path)).ToList();
            stl = stl.Where(x => !string.IsNullOrEmpty(x.Path) && File.Exists(x.Path)).ToList();
            if (scad.Count == 0 && stl.Count == 0) ScanFallback(scad, stl);
            scad = FoldVersions(scad);
            scad = scad.OrderByDescending(x => x.Mtime).Take(list.RowCount).ToList();
            stl = stl.OrderByDescending(x => x.Mtime).Take(list.RowCount).ToList();
            previewPaths.Clear();
            renderErrors.Clear();
            versionBadges.Clear();
            foreach (var item in scad)
                if (item.Others > 0) versionBadges[item.Path] = "v" + item.Version + " · ещё " + item.Others;
            foreach (var item in scad) if (!string.IsNullOrEmpty(item.Error)) renderErrors[item.Path] = item.Error;
            foreach (var item in scad) if (!string.IsNullOrEmpty(item.Contact)) previewPaths[item.Path] = item.Contact;
            foreach (var item in stl) if (!string.IsNullOrEmpty(item.Preview)) previewPaths[item.Path] = item.Preview;
            var selected = new HashSet<string>(list.Selected, StringComparer.OrdinalIgnoreCase);
            list.LeftFiles = scad.Select(x => x.Path).ToList();
            list.RightFiles = stl.Select(x => x.Path).ToList();
            list.SetFiles(list.LeftFiles, list.RightFiles);
            list.Selected.Clear();
            foreach (var path in selected)
                if (list.LeftFiles.Contains(path, StringComparer.OrdinalIgnoreCase) ||
                    list.RightFiles.Contains(path, StringComparer.OrdinalIgnoreCase))
                    list.Selected.Add(path);
            list.Invalidate();
            OpenTrace("LoadData end");
        }

        static List<FileItem> ReadItems(Dictionary<string, object> json, string key)
        {
            var result = new List<FileItem>();
            object raw;
            if (!json.TryGetValue(key, out raw)) return result;
            var rows = raw as System.Collections.IEnumerable;
            if (rows == null) return result;
            foreach (var row in rows)
            {
                var map = row as Dictionary<string, object>;
                if (map == null) continue;
                result.Add(new FileItem
                {
                    Path = TextValue(map, "path"),
                    Name = TextValue(map, "name"),
                    Mtime = Number(map, "mtime"),
                    Contact = TextValue(map, "contact"),
                    Preview = TextValue(map, "preview"),
                    Gallery = TextValue(map, "gallery"),
                    Error = TextValue(map, "error"),
                    Family = TextValue(map, "family"),
                    Version = (int)Number(map, "version"),
                });
            }
            return result;
        }

        /// <summary>
        /// One row per model: the highest version stands for its family (then the newest file);
        /// the older versions are only counted, see the badge. Files without a family stay as they are.
        /// </summary>
        static List<FileItem> FoldVersions(List<FileItem> items)
        {
            var rows = new List<FileItem>();
            var byFamily = new Dictionary<string, FileItem>(StringComparer.Ordinal);
            foreach (var item in items)
            {
                FileItem current;
                if (string.IsNullOrEmpty(item.Family) || !byFamily.TryGetValue(item.Family, out current))
                {
                    item.Others = 0;
                    rows.Add(item);
                    if (!string.IsNullOrEmpty(item.Family)) byFamily[item.Family] = item;
                    continue;
                }
                bool newer = item.Version > current.Version || (item.Version == current.Version && item.Mtime > current.Mtime);
                if (newer)
                {
                    item.Others = current.Others + 1;
                    rows[rows.IndexOf(current)] = item;
                    byFamily[item.Family] = item;
                }
                else current.Others++;
            }
            return rows;
        }

        string GetVersionBadge(string path)
        {
            string text;
            return !string.IsNullOrEmpty(path) && versionBadges.TryGetValue(path, out text) ? text : null;
        }

        /// <summary>The versions page of a model: every version, previews side by side, code diff.</summary>
        void OpenVersions(string path)
        {
            Launch("family", path);
            Close();
        }

        static string TextValue(Dictionary<string, object> map, string key)
        {
            object value;
            return map.TryGetValue(key, out value) && value != null ? value.ToString() : "";
        }

        static double Number(Dictionary<string, object> map, string key)
        {
            object value;
            double number;
            return map.TryGetValue(key, out value) && value != null && double.TryParse(value.ToString(), out number) ? number : 0;
        }

        void ScanFallback(List<FileItem> scad, List<FileItem> stl)
        {
            foreach (string folder in roots)
            {
                if (!Directory.Exists(folder)) continue;
                foreach (var path in Directory.GetFiles(folder, "*.scad"))
                {
                    var renderDir = RenderDirOf(path);
                    var contact = Path.Combine(renderDir, "contact.png");
                    scad.Add(new FileItem { Path = path, Name = Path.GetFileName(path), Mtime = File.GetLastWriteTime(path).ToUniversalTime().Subtract(new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds, Contact = File.Exists(contact) ? contact : "", Gallery = Path.Combine(renderDir, "index.html") });
                }
                foreach (var path in Directory.GetFiles(folder, "*.stl"))
                {
                    if (File.Exists(Path.Combine(folder, Path.GetFileNameWithoutExtension(path) + ".scad"))) continue;
                    stl.Add(new FileItem { Path = path, Name = Path.GetFileName(path), Mtime = File.GetLastWriteTime(path).ToUniversalTime().Subtract(new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds });
                }
            }
        }

        /// <summary>The render folder sits next to its source, whichever watched folder that is.</summary>
        static string RenderDirOf(string scadPath)
        {
            return Path.Combine(Path.GetDirectoryName(scadPath), Path.GetFileNameWithoutExtension(scadPath) + "_renders");
        }

        string GetRenderError(string path)
        {
            string message;
            return !string.IsNullOrEmpty(path) && renderErrors.TryGetValue(path, out message) ? message : null;
        }

        void ShowPreview(string path)
        {
            hoveredPreviewPath = path;
            if (string.IsNullOrEmpty(path)) { preview.HideImage(); return; }
            string imagePath;
            if (!previewPaths.TryGetValue(path, out imagePath) || !File.Exists(imagePath))
            {
                preview.HideImage();
                return;
            }
            Bitmap cached;
            lock (previewCacheLock) previewCache.TryGetValue(imagePath, out cached);
            if (cached != null)
            {
                var show = System.Diagnostics.Stopwatch.StartNew();
                preview.ShowBitmap(cached);
                OpenTrace("ShowBitmap cache " + show.ElapsedMilliseconds + "ms");
                return;
            }

            // Cache miss: return immediately so the row highlight paints;
            // the preview is decoded on the background worker.
            OpenTrace("preview miss " + Path.GetFileName(imagePath));
            QueuePreview(imagePath);
        }

        void QueuePreview(string imagePath)
        {
            lock (previewCacheLock)
            {
                if (previewCache.ContainsKey(imagePath) || !previewsLoading.Add(imagePath)) return;
            }
            System.Threading.ThreadPool.QueueUserWorkItem(delegate
            {
                Bitmap built = null;
                ThreadPriority oldPriority = Thread.CurrentThread.Priority;
                try
                {
                    try { Thread.CurrentThread.Priority = ThreadPriority.BelowNormal; } catch { }
                    built = BuildPreviewBitmap(imagePath);
                }
                catch { }
                finally
                {
                    try { Thread.CurrentThread.Priority = oldPriority; } catch { }
                }
                try
                {
                    if (IsDisposed)
                    {
                        if (built != null) built.Dispose();
                        return;
                    }
                    BeginInvoke((Action)delegate
                    {
                        if (built == null)
                        {
                            lock (previewCacheLock) previewsLoading.Remove(imagePath);
                            return;
                        }
                        lock (previewCacheLock)
                        {
                            previewsLoading.Remove(imagePath);
                            Bitmap existing;
                            if (previewCache.TryGetValue(imagePath, out existing))
                            {
                                built.Dispose();
                                built = existing;
                            }
                            else previewCache[imagePath] = built;
                        }
                        if (Visible && string.Equals(HoveredImagePath(), imagePath, StringComparison.OrdinalIgnoreCase))
                        {
                            var show = System.Diagnostics.Stopwatch.StartNew();
                            preview.ShowBitmap(built);
                            OpenTrace("ShowBitmap async " + show.ElapsedMilliseconds + "ms");
                        }
                    });
                }
                catch { if (built != null) built.Dispose(); }
            });
        }

        string HoveredImagePath()
        {
            string imagePath;
            return hoveredPreviewPath != null && previewPaths.TryGetValue(hoveredPreviewPath, out imagePath) ? imagePath : null;
        }

        Bitmap BuildPreviewBitmap(string imagePath)
        {
            using (var stream = new FileStream(imagePath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            using (var source = Image.FromStream(stream))
            {
                var area = Screen.PrimaryScreen.WorkingArea;
                int maxW = Math.Max(200, (int)(area.Width * 0.66));
                int maxH = Math.Max(150, (int)(area.Height * 0.60));
                double k = Math.Min((double)maxW / source.Width, (double)maxH / source.Height);
                int w = Math.Max(80, (int)(source.Width * k));
                int h = Math.Max(60, (int)(source.Height * k));
                int bw = Math.Max(5, w / 260);
                int radius = Math.Max(6, w / 120);
                var scaled = new Bitmap(w, h, System.Drawing.Imaging.PixelFormat.Format32bppArgb);
                using (var g = Graphics.FromImage(scaled))
                {
                    g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
                    g.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.Bilinear;
                    g.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.Half;
                    using (var round = Rounded.Rect(bw / 2f, bw / 2f, w - bw, h - bw, radius))
                    {
                        g.SetClip(round);
                        g.DrawImage(source, 0, 0, w, h);
                        g.ResetClip();
                        using (var pen = new Pen(Color.FromArgb(255, Theme.Accent.R, Theme.Accent.G, Theme.Accent.B), bw))
                            g.DrawPath(pen, round);
                    }
                }
                return scaled;
            }
        }

        void OpenFile(string path, bool fromLeft)
        {
            if (fromLeft)
            {
                var gallery = Path.Combine(RenderDirOf(path), "index.html");
                if (File.Exists(gallery)) Launch("gallery", gallery);
                else Launch("render-file", path);
            }
            else
            {
                Launch("view-stl", path);
            }
            Close();
        }

        void OpenSelected()
        {
            if (list.Selected.Count == 0) return;
            var files = list.Selected.ToList();
            foreach (var path in files)
            {
                if (list.LeftFiles.Contains(path)) OpenFileNoClose(path, true);
                else if (list.RightFiles.Contains(path)) OpenFileNoClose(path, false);
            }
            Close();
        }

        void OpenFileNoClose(string path, bool fromLeft)
        {
            if (fromLeft)
            {
                var gallery = Path.Combine(RenderDirOf(path), "index.html");
                if (File.Exists(gallery)) Launch("gallery", gallery);
                else Launch("render-file", path);
            }
            else Launch("view-stl", path);
        }

        void Notify(string body, bool error = false)
        {
            try
            {
                string appRoot = Path.GetDirectoryName(backend);
                string dir = Path.Combine(appRoot, "scad-variants", "state", "notifications");
                Directory.CreateDirectory(dir);
                var payload = new Dictionary<string, object>
                {
                    { "title", "SCAD Render" },
                    { "body", body },
                    { "icon", error ? "error" : "info" }
                };
                File.WriteAllText(Path.Combine(dir, Guid.NewGuid().ToString("N") + ".json"),
                    new JavaScriptSerializer().Serialize(payload), new UTF8Encoding(false));
            }
            catch { }
        }

        void Launch(string mode, string path)
        {
            if (!File.Exists(backend)) return;
            try
            {
                var info = new ProcessStartInfo(backend);
                info.Arguments = mode + " \"" + path + "\"";
                info.UseShellExecute = false;
                info.CreateNoWindow = true;
                info.WindowStyle = ProcessWindowStyle.Hidden;
                Process.Start(info);
            }
            catch (Exception ex) { Notify("Не удалось открыть: " + ex.Message, true); }
        }

        void CopyFile(string path)
        {
            try
            {
                var files = new StringCollection();
                files.Add(path);
                Clipboard.SetFileDropList(files);
                Notify("Файл в буфере: " + Path.GetFileName(path));
            }
            catch { }
        }

        void CopyFileSilent(string path)
        {
            try
            {
                var files = new StringCollection();
                files.Add(path);
                Clipboard.SetFileDropList(files);
            }
            catch { }
        }

        void ApplyRenamedPath(string oldPath, string newPath)
        {
            ReplacePath(list.LeftFiles, oldPath, newPath);
            ReplacePath(list.RightFiles, oldPath, newPath);
            if (list.Selected.Remove(oldPath)) list.Selected.Add(newPath);
            ReplaceMapKey(previewPaths, oldPath, newPath);
            ReplaceMapKey(renderErrors, oldPath, newPath);
            ReplaceMapKey(versionBadges, oldPath, newPath);
            if (string.Equals(hoveredPreviewPath, oldPath, StringComparison.OrdinalIgnoreCase)) hoveredPreviewPath = newPath;
            list.SetFiles(list.LeftFiles, list.RightFiles);
            list.Invalidate();
        }

        static void ReplacePath(List<string> paths, string oldPath, string newPath)
        {
            if (paths == null) return;
            for (int i = 0; i < paths.Count; i++)
                if (string.Equals(paths[i], oldPath, StringComparison.OrdinalIgnoreCase)) paths[i] = newPath;
        }

        static void ReplaceMapKey(Dictionary<string, string> map, string oldPath, string newPath)
        {
            string value;
            if (!map.TryGetValue(oldPath, out value)) return;
            map.Remove(oldPath);
            map[newPath] = value;
        }

        static string AgeLabel(string path)
        {
            try
            {
                TimeSpan age = DateTime.Now - File.GetLastWriteTime(path);
                if (age.TotalMilliseconds < 0) age = TimeSpan.Zero;
                if (age.TotalMinutes < 60) return ((int)age.TotalMinutes).ToString("00") + "m";
                if (age.TotalHours < 24) return ((int)age.TotalHours).ToString("00") + "h";
                if (age.TotalDays < 30) return ((int)age.TotalDays).ToString("00") + "d";
                if (age.TotalDays < 365) return ((int)(age.TotalDays / 30)).ToString("00") + "M";
                return ((int)(age.TotalDays / 365)).ToString("00") + "y";
            }
            catch { return ""; }
        }

        static List<string> CollectRenameSuggestions(string path)
        {
            List<string> names = new List<string>();
            try
            {
                string folder = Path.GetDirectoryName(path);
                string ext = Path.GetExtension(path);
                string pattern = string.IsNullOrEmpty(ext) ? "*" : "*" + ext;
                foreach (string file in Directory.GetFiles(folder, pattern, System.IO.SearchOption.TopDirectoryOnly))
                {
                    string name = Path.GetFileNameWithoutExtension(file);
                    if (!string.IsNullOrEmpty(name)) names.Add(name);
                }
            }
            catch { }
            return names;
        }

        void RenameFile(string path, string name)
        {
            try
            {
                string folder = Path.GetDirectoryName(path);
                string extension = Path.GetExtension(path);
                string target = Path.Combine(folder, name + extension);
                if (string.Equals(path, target, StringComparison.OrdinalIgnoreCase))
                {
                    LoadData();
                    return;
                }
                if (File.Exists(target)) { Notify("Файл с таким именем уже есть", true); return; }
                File.Move(path, target);
                ApplyRenamedPath(path, target);
            }
            catch (Exception ex) { Notify("Не удалось переименовать: " + ex.Message, true); }
        }

        void Reveal(string path)
        {
            try { Process.Start("explorer.exe", "/select,\"" + path + "\""); } catch { }
            Close();
        }

        void TerminalReveal(string path)
        {
            string folder = Path.GetDirectoryName(path);
            try { Clipboard.SetText(Path.GetFileName(path)); } catch { }
            Close();
            System.Threading.ThreadPool.QueueUserWorkItem(delegate { OpenTerminalAt(folder); });
        }

        static string TerminalScript()
        {
            return "$o = $function:prompt; " +
                   "function global:prompt { $Host.UI.RawUI.WindowTitle = 'SCAD Render: ' + (Get-Location).Path; & $o }; " +
                   "$Host.UI.RawUI.WindowTitle = 'SCAD Render: ' + (Get-Location).Path";
        }

        static string EncodeScript(string text)
        {
            return Convert.ToBase64String(Encoding.Unicode.GetBytes(text));
        }

        void OpenTerminalAt(string folder)
        {
            try
            {
                if (TryActivateTerminalTab(folder)) return;
                bool running = Process.GetProcessesByName("WindowsTerminal").Length > 0;
                string args = "pwsh.exe -NoExit -EncodedCommand " + EncodeScript(TerminalScript());
                if (running) Process.Start("wt.exe", "-w 0 new-tab -d \"" + folder + "\" " + args);
                else Process.Start("wt.exe", "new-tab -d \"" + folder + "\" " + args);
                System.Threading.Thread.Sleep(400);
                BringTerminalToFront();
            }
            catch
            {
                try { Process.Start("cmd.exe", "/K cd /d \"" + folder + "\""); } catch { }
            }
        }

        void ForceForeground(IntPtr hwnd)
        {
            try
            {
                if (IsIconic(hwnd)) ShowWindow(hwnd, 9);
                SetForegroundWindow(hwnd);
            }
            catch { }
        }

        void BringTerminalToFront()
        {
            try
            {
                IntPtr found = IntPtr.Zero;
                EnumWindows(delegate(IntPtr h, IntPtr l)
                {
                    var name = new StringBuilder(128);
                    GetClassName(h, name, 128);
                    if (name.ToString() == "CASCADIA_HOSTING_WINDOW_CLASS" && IsWindowVisible(h))
                    {
                        found = h;
                        return false;
                    }
                    return true;
                }, IntPtr.Zero);
                if (found != IntPtr.Zero) ForceForeground(found);
            }
            catch { }
        }

        bool TryActivateTerminalTab(string folder)
        {
            try
            {
                AutomationElement root = AutomationElement.RootElement;
                var windows = root.FindAll(TreeScope.Children,
                    new PropertyCondition(AutomationElement.ClassNameProperty, "CASCADIA_HOSTING_WINDOW_CLASS"));
                foreach (AutomationElement window in windows)
                {
                    var tabs = window.FindAll(TreeScope.Descendants,
                        new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.TabItem));
                    foreach (AutomationElement tab in tabs)
                    {
                        string name = tab.Current.Name ?? "";
                        if (name.IndexOf(folder, StringComparison.OrdinalIgnoreCase) < 0) continue;
                        object pattern;
                        if (tab.TryGetCurrentPattern(SelectionItemPattern.Pattern, out pattern))
                        {
                            ((SelectionItemPattern)pattern).Select();
                            ForceForeground(new IntPtr(window.Current.NativeWindowHandle));
                            return true;
                        }
                    }
                }
            }
            catch { }
            return false;
        }

        void DeleteFile(string path)
        {
            PrepareRestore(path);
            try
            {
                FileSystem.DeleteFile(path, UIOption.OnlyErrorDialogs, RecycleOption.SendToRecycleBin);
                if (File.Exists(path)) ClearRestore();
                LoadData();
            }
            catch { ClearRestore(); Notify("Не удалось удалить: " + Path.GetFileName(path), true); }
        }

        void DeleteSelected()
        {
            if (list.Selected.Count == 0)
            {
                Notify("Ничего не выбрано");
                return;
            }

            int deleted = 0;
            foreach (var path in list.Selected.ToList())
            {
                try
                {
                    PrepareRestore(path);
                    FileSystem.DeleteFile(path, UIOption.OnlyErrorDialogs, RecycleOption.SendToRecycleBin);
                    if (!File.Exists(path)) deleted++;
                    else ClearRestore();
                }
                catch { ClearRestore(); }
            }
            if (deleted == 0)
            {
                ClearRestore();
                Notify("Не удалось удалить", true);
                return;
            }
            list.Selected.Clear();
            LoadData();
        }

        void LoadRestoreState()
        {
            try
            {
                if (!File.Exists(restoreData) || !File.Exists(restoreMeta)) return;
                string path = File.ReadAllText(restoreMeta).Trim();
                if (string.IsNullOrEmpty(path) || !Path.IsPathRooted(path)) return;
                restorePath = path;
                list.RestoreAvailable = true;
            }
            catch { }
        }

        void PrepareRestore(string path)
        {
            try
            {
                if (string.IsNullOrEmpty(path) || !File.Exists(path)) return;
                Directory.CreateDirectory(Path.GetDirectoryName(restoreData));
                string dataTemp = restoreData + ".tmp";
                string metaTemp = restoreMeta + ".tmp";
                File.Copy(path, dataTemp, true);
                File.WriteAllText(metaTemp, path, new UTF8Encoding(false));
                if (File.Exists(restoreData)) File.Delete(restoreData);
                if (File.Exists(restoreMeta)) File.Delete(restoreMeta);
                File.Move(dataTemp, restoreData);
                File.Move(metaTemp, restoreMeta);
                restorePath = path;
                list.RestoreAvailable = true;
                list.Invalidate();
            }
            catch { ClearRestore(); }
        }

        void ClearRestore()
        {
            restorePath = null;
            try { if (File.Exists(restoreData)) File.Delete(restoreData); } catch { }
            try { if (File.Exists(restoreMeta)) File.Delete(restoreMeta); } catch { }
            list.RestoreAvailable = false;
            list.Invalidate();
        }

        void RestoreLastFile()
        {
            try
            {
                if (string.IsNullOrEmpty(restorePath) || !File.Exists(restoreData))
                {
                    ClearRestore();
                    return;
                }
                if (File.Exists(restorePath))
                {
                    Notify("Файл уже существует: " + Path.GetFileName(restorePath), true);
                    return;
                }
                string folder = Path.GetDirectoryName(restorePath);
                Directory.CreateDirectory(folder);
                File.Copy(restoreData, restorePath, false);
                string restored = restorePath;
                ClearRestore();
                string ext = Path.GetExtension(restored);
                if (string.Equals(ext, ".stl", StringComparison.OrdinalIgnoreCase))
                {
                    if (!list.RightFiles.Contains(restored, StringComparer.OrdinalIgnoreCase)) list.RightFiles.Insert(0, restored);
                }
                else if (!list.LeftFiles.Contains(restored, StringComparer.OrdinalIgnoreCase))
                {
                    list.LeftFiles.Insert(0, restored);
                }
                list.SetFiles(list.LeftFiles, list.RightFiles);
                list.Invalidate();
            }
            catch (Exception ex) { Notify("Не удалось восстановить: " + ex.Message, true); }
        }

        public void SetRenameIcon(int index)
        {
            list.SetRenameIcon(index);
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            outsideWatch.Stop();
            if (escapeHook != null) escapeHook.Dispose();
            preview.HideImage();
            list.CancelInlineRename();
            preview.Dispose();
            lock (previewCacheLock)
            {
                foreach (var image in previewCache.Values) image.Dispose();
                previewCache.Clear();
            }
            if (touchpad != null) touchpad.Dispose();
            base.OnFormClosed(e);
        }
    }

    static class Program
    {
        [STAThread]
        static void Main(string[] args)
        {
            try { DpiNative.SetProcessDpiAwarenessContext(new IntPtr(-4)); } catch { }
            try { DpiNative.SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads", "Claude");
            string index = "";
            string backend = "";
            int anchorTop = 0, anchorX = 0;
            for (int i = 0; i + 1 < args.Length; i++)
            {
                if (args[i] == "--root") root = args[++i];
                else if (args[i] == "--index") index = args[++i];
                else if (args[i] == "--backend") backend = args[++i];
                else if (args[i] == "--anchor-top") int.TryParse(args[++i], out anchorTop);
                else if (args[i] == "--anchor-x") int.TryParse(args[++i], out anchorX);
            }
            if (index == "") index = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "index.json");
            if (backend == "") backend = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "SCADRenderer.exe");
            bool created;
            using (var mutex = new Mutex(true, @"Local\ScadRecentList", out created))
            {
                if (!created) return;
                Application.Run(new RecentForm(root, index, backend, anchorTop, anchorX));
            }
        }
    }
}
