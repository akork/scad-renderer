// Full C# tray for SCAD Renderer.
// The Python executable remains the rendering/gallery backend.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Management;
using System.Windows.Forms;
using ScadRecent;

namespace ScadTray
{
    static class Native
    {
        [StructLayout(LayoutKind.Sequential)]
        public struct RECT { public int Left, Top, Right, Bottom; }

        [StructLayout(LayoutKind.Sequential)]
        public struct NOTIFYICONIDENTIFIER
        {
            public uint cbSize;
            public IntPtr hWnd;
            public uint uID;
            public Guid guidItem;
        }

        [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
        public static extern int Shell_NotifyIconGetRect(ref NOTIFYICONIDENTIFIER identifier, out RECT iconLocation);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        public static extern IntPtr FindWindow(string className, string windowName);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        public static extern IntPtr FindWindowEx(IntPtr parent, IntPtr after, string className, string windowName);

        [DllImport("user32.dll")]
        public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);

        [DllImport("user32.dll")]
        public static extern bool SetProcessDPIAware();

        [DllImport("user32.dll")]
        public static extern bool SetProcessDpiAwarenessContext(IntPtr value);

        [DllImport("user32.dll")]
        public static extern bool DestroyIcon(IntPtr handle);
    }

    /// <summary>Stops every child process owned by this installation.</summary>
    static class TrayProcesses
    {
        public static void Stop(string appRoot, string stateDir)
        {
            var killed = new System.Collections.Generic.List<string>();
            string rootPrefix = Path.GetFullPath(appRoot).TrimEnd('\\') + "\\";
            try
            {
                using (var searcher = new ManagementObjectSearcher(
                    "SELECT ProcessId, Name, ExecutablePath FROM Win32_Process"))
                {
                    foreach (ManagementObject item in searcher.Get())
                    {
                        string name = Convert.ToString(item["Name"]);
                        string path = Convert.ToString(item["ExecutablePath"]);
                        if (string.IsNullOrEmpty(path)) continue;
                        if (!path.StartsWith(rootPrefix, StringComparison.OrdinalIgnoreCase)) continue;
                        if (name.Equals("ScadTray.exe", StringComparison.OrdinalIgnoreCase)) continue;
                        if (!name.Equals("ScadRecent.exe", StringComparison.OrdinalIgnoreCase) &&
                            !name.Equals("SCADRenderer.exe", StringComparison.OrdinalIgnoreCase)) continue;
                        int pid = Convert.ToInt32(item["ProcessId"]);
                        killed.Add(pid + " " + name);
                        try
                        {
                            var psi = new ProcessStartInfo("taskkill.exe", "/PID " + pid + " /T /F");
                            psi.UseShellExecute = false;
                            psi.CreateNoWindow = true;
                            psi.WindowStyle = ProcessWindowStyle.Hidden;
                            using (var proc = Process.Start(psi)) proc.WaitForExit(5000);
                        }
                        catch { }
                    }
                }
            }
            catch { }
            try
            {
                Directory.CreateDirectory(stateDir);
                File.AppendAllText(Path.Combine(stateDir, "tray-exit.log"),
                    DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " exit; killed=" +
                    (killed.Count == 0 ? "none" : string.Join(", ", killed)) + Environment.NewLine);
            }
            catch { }
            try { File.Delete(Path.Combine(stateDir, "gallery-server.json")); } catch { }
        }
    }

    sealed class TrayContext : ApplicationContext
    {
        static readonly string[] IconNames =
        {
            "01 · Benchy · силуэт",
            "02 · Benchy · детали",
            "03 · Benchy · слои",
            "04 · Benchy · контур",
            "05 · Сопло",
            "06 · Сопло и слой",
            "07 · Сопло и капля",
            "08 · Куб",
            "09 · Куб из слоёв",
            "10 · Куб-каркас"
        };
        static readonly int[] IconPercents = { 90, 100, 110, 120, 130 };

        readonly string appRoot;
        readonly string backend;
        readonly string stateDir;
        readonly string version;
        readonly NotifyIcon tray = new NotifyIcon();
        readonly ContextMenuStrip menu = new ContextMenuStrip();
        readonly System.Windows.Forms.Timer tick = new System.Windows.Forms.Timer();
        readonly string progressDir;
        readonly string recentPath;
        readonly string notificationsDir;
        readonly string iconSettings;
        int iconIndex;
        int iconPercent = 100;
        int renameIconIndex;
        RecentForm recentForm;

        public TrayContext()
        {
            appRoot = FindAppRoot();
            Theme.Load(appRoot);
            backend = Path.Combine(appRoot, "SCADRenderer.exe");
            stateDir = Path.Combine(appRoot, "scad-variants", "state");
            progressDir = Path.Combine(stateDir, "progress");
            recentPath = Path.Combine(appRoot, "scad-drop", "state", "recent.json");
            notificationsDir = Path.Combine(stateDir, "notifications");
            Directory.CreateDirectory(notificationsDir);
            iconSettings = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "ScadTray", "icon.txt");
            LoadIconStyle();
            version = ReadVersion();

            tray.Text = "SCAD Render " + version;
            tray.Icon = LoadStyledIcon();
            tray.ContextMenuStrip = menu;
            tray.Visible = true;
            tray.MouseClick += delegate(object sender, MouseEventArgs e)
            {
                OpenTrace("tray MouseClick " + e.Button);
                if (e.Button == MouseButtons.Left) ShowRecent();
            };
            menu.Opening += delegate { BuildMenu(); };

            tick.Interval = 2000;
            tick.Tick += delegate { UpdateTooltip(); };
            tick.Start();

            StartWatcher();
            ThreadPool.QueueUserWorkItem(delegate { try { RecentForm.WarmJit(); } catch { } });
            UpdateTooltip();
            var notifications = new System.Windows.Forms.Timer();
            notifications.Interval = 800;
            notifications.Tick += delegate { DrainNotifications(); };
            notifications.Start();
        }

        internal static string FindAppRoot()
        {
            string baseDir = Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory);
            string current = baseDir;
            for (int i = 0; i < 3 && !string.IsNullOrEmpty(current); i++)
            {
                if (File.Exists(Path.Combine(current, "SCADRenderer.exe"))) return current;
                string parent = Path.GetFullPath(Path.Combine(current, ".."));
                if (parent == current) break;
                current = parent;
            }
            return baseDir;
        }

        string ReadVersion()
        {
            try
            {
                string v = File.ReadAllText(Path.Combine(appRoot, "VERSION")).Trim();
                string b = File.ReadAllText(Path.Combine(appRoot, "BUILD")).Trim();
                int build;
                return int.TryParse(b, out build) && build > 0 ? v + "-dev." + build : v;
            }
            catch { return "unknown"; }
        }

        Icon LoadIcon()
        {
            try
            {
                if (File.Exists(backend))
                {
                    Icon icon = Icon.ExtractAssociatedIcon(backend);
                    if (icon != null) return icon;
                }
            }
            catch { }
            return SystemIcons.Application;
        }

        void Notify(string text, ToolTipIcon icon = ToolTipIcon.Info)
        {
            try { tray.ShowBalloonTip(2500, "SCAD Render", text, icon); } catch { }
        }

        void DrainNotifications()
        {
            BalloonRequest request = Interlocked.Exchange(ref pendingBalloon, null);
            if (request != null) Notify(request.Text, request.Icon);
            try
            {
                if (!Directory.Exists(notificationsDir)) return;
                foreach (string file in Directory.GetFiles(notificationsDir, "*.json"))
                {
                    try
                    {
                        var data = ReadJson(file);
                        string title = Text(data, "title", "SCAD Render");
                        string body = Text(data, "body", "");
                        string kind = Text(data, "icon", "info");
                        ToolTipIcon icon = kind == "error" ? ToolTipIcon.Error : ToolTipIcon.Info;
                        if (!string.IsNullOrEmpty(body)) tray.ShowBalloonTip(2500, title, body, icon);
                    }
                    catch { }
                    try { File.Delete(file); } catch { }
                }
            }
            catch { }
        }

        void LoadIconStyle()
        {
            try
            {
                if (!File.Exists(iconSettings)) return;
                string[] parts = File.ReadAllText(iconSettings).Trim().Split(' ');
                int index, percent;
                if (parts.Length > 0 && int.TryParse(parts[0], out index) && index >= 0 && index < IconNames.Length) iconIndex = index;
                if (parts.Length > 1 && int.TryParse(parts[1], out percent) && IconPercents.Contains(percent)) iconPercent = percent;
                int rename;
                if (parts.Length > 2 && int.TryParse(parts[2], out rename) && rename >= 0 && rename < RenameIcon.Count) renameIconIndex = rename;
            }
            catch { }
        }

        void SaveIconStyle()
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(iconSettings));
                File.WriteAllText(iconSettings, iconIndex + " " + iconPercent + " " + renameIconIndex);
            }
            catch { }
        }

        Icon LoadStyledIcon()
        {
            try
            {
                string file = Path.Combine(appRoot, "tray", "icons",
                    "icon-" + (iconIndex + 1).ToString("00") + "-" + iconPercent + ".png");
                if (File.Exists(file))
                {
                    int size = Math.Max(16, SystemInformation.SmallIconSize.Width);
                    using (var source = new Bitmap(file))
                    using (var small = new Bitmap(size, size))
                    {
                        using (var g = Graphics.FromImage(small))
                        {
                            g.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
                            g.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.HighQuality;
                            g.DrawImage(source, 0, 0, size, size);
                        }
                        IntPtr handle = small.GetHicon();
                        try
                        {
                            using (Icon temp = Icon.FromHandle(handle)) return (Icon)temp.Clone();
                        }
                        finally { Native.DestroyIcon(handle); }
                    }
                }
            }
            catch { }
            return LoadIcon();
        }

        void ApplyIcon()
        {
            Icon old = tray.Icon;
            tray.Icon = LoadStyledIcon();
            if (old != null) old.Dispose();
        }

        void SetIconStyle(int index)
        {
            iconIndex = index;
            SaveIconStyle();
            ApplyIcon();
            BuildMenu();
        }

        void SetRenameIcon(int index)
        {
            renameIconIndex = Math.Max(0, Math.Min(RenameIcon.Count - 1, index));
            SaveIconStyle();
            if (recentForm != null && !recentForm.IsDisposed) recentForm.SetRenameIcon(renameIconIndex);
            if (menu.Visible) menu.Close();
            BuildMenu();
        }

        ToolStripDropDown BuildRenameIconDropDown()
        {
            var panel = new TableLayoutPanel();
            panel.ColumnCount = 5;
            panel.RowCount = 2;
            panel.AutoSize = true;
            panel.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            panel.Padding = new Padding(4);
            panel.Margin = Padding.Empty;
            panel.BackColor = Color.FromArgb(246, 247, 249);
            for (int i = 0; i < RenameIcon.Count; i++)
            {
                int index = i;
                var cell = new RenameIconChoice(index, index == renameIconIndex);
                cell.Click += delegate { SetRenameIcon(index); };
                panel.Controls.Add(cell, i % 5, i / 5);
            }
            var host = new ToolStripControlHost(panel);
            host.AutoSize = true;
            host.Margin = Padding.Empty;
            host.Padding = Padding.Empty;
            var drop = new ToolStripDropDown();
            drop.AutoSize = true;
            drop.Padding = Padding.Empty;
            drop.BackColor = Color.FromArgb(246, 247, 249);
            drop.Items.Add(host);
            return drop;
        }

        void SetIconScale(int percent)
        {
            iconPercent = percent;
            SaveIconStyle();
            ApplyIcon();
            BuildMenu();
        }

        void StartWatcher()
        {
            if (!File.Exists(backend)) return;
            try
            {
                // No --root: the watcher reads the folders from ui-settings.json on every pass.
                var psi = new ProcessStartInfo(backend, "watch-library");
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.WindowStyle = ProcessWindowStyle.Hidden;
                Process.Start(psi);
            }
            catch { }
        }

        Dictionary<string, object> ReadJson(string path)
        {
            try
            {
                if (!File.Exists(path)) return new Dictionary<string, object>();
                return new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(path))
                    ?? new Dictionary<string, object>();
            }
            catch { return new Dictionary<string, object>(); }
        }

        string Text(Dictionary<string, object> map, string key, string fallback = "")
        {
            object value;
            return map.TryGetValue(key, out value) && value != null ? value.ToString() : fallback;
        }

        bool AutoOpen
        {
            get { return UiSettings.Bool(UiSettings.Read(appRoot), "auto_open_results", true); }
            set { UiSettings.Set(appRoot, "auto_open_results", value); }
        }

        string SlotsRoot
        {
            get
            {
                string text = UiSettings.Text(UiSettings.Read(appRoot), "slots_root", "");
                if (string.IsNullOrWhiteSpace(text))
                    text = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "slicer-slots");
                return text;
            }
            set { UiSettings.Set(appRoot, "slots_root", value); }
        }

        void BuildMenu()
        {
            menu.Items.Clear();
            var versionItem = new ToolStripMenuItem("Версия: " + version) { Enabled = false };
            menu.Items.Add(versionItem);

            int running = 0;
            foreach (var entry in ActiveTasks())
            {
                running++;
                menu.Items.Add(new ToolStripMenuItem(entry) { Enabled = false });
            }
            if (running == 0)
                menu.Items.Add(new ToolStripMenuItem("Активных рендеров нет") { Enabled = false });

            menu.Items.Add(new ToolStripSeparator());
            var auto = new ToolStripMenuItem("Автоматически открывать результаты");
            auto.CheckOnClick = true;
            auto.Checked = AutoOpen;
            auto.Click += delegate { AutoOpen = auto.Checked; };
            menu.Items.Add(auto);
            menu.Items.Add(new ToolStripSeparator());

            var recent = RecentRenders();
            if (recent.Count == 0)
            {
                menu.Items.Add(new ToolStripMenuItem("Рендеров пока нет") { Enabled = false });
            }
            else
            {
                menu.Items.Add(new ToolStripMenuItem("Недавние рендеры") { Enabled = false });
                foreach (var item in recent)
                {
                    var entry = item;
                    var mi = new ToolStripMenuItem(entry.Name);
                    mi.ToolTipText = entry.Index;
                    mi.Click += delegate { Launch("gallery", entry.Index); };
                    menu.Items.Add(mi);
                }
            }

            menu.Items.Add(new ToolStripSeparator());

            var iconMenu = new ToolStripMenuItem("Иконка");
            for (int i = 0; i < IconNames.Length; i++)
            {
                int index = i;
                var item = new ToolStripMenuItem(IconNames[i]);
                item.Checked = iconIndex == index;
                item.Click += delegate { SetIconStyle(index); };
                iconMenu.DropDownItems.Add(item);
            }
            var renameIconMenu = new ToolStripMenuItem("Карандаш переименования");
            renameIconMenu.DropDown = BuildRenameIconDropDown();
            iconMenu.DropDownItems.Add(renameIconMenu);
            iconMenu.DropDownItems.Add(new ToolStripSeparator());
            var sizeMenu = new ToolStripMenuItem("Размер рисунка");
            foreach (int percent in IconPercents)
            {
                int value = percent;
                var item = new ToolStripMenuItem(percent + " %");
                item.Checked = iconPercent == percent;
                item.Click += delegate { SetIconScale(value); };
                sizeMenu.DropDownItems.Add(item);
            }
            iconMenu.DropDownItems.Add(sizeMenu);
            menu.Items.Add(iconMenu);
            menu.Items.Add(BuildThemeMenu());

            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add(BuildFoldersMenu());
            menu.Items.Add(BuildCleanupMenu());
            var slots = new ToolStripMenuItem("Слоты: " + SlotsRoot);
            var slotsMenu = new ToolStripMenuItem("Открыть папку слотов");
            slotsMenu.Click += delegate { OpenFolder(SlotsRoot); };
            slots.DropDownItems.Add(slotsMenu);
            var chooseSlots = new ToolStripMenuItem("Выбрать папку…");
            chooseSlots.Click += delegate { ChooseSlots(); };
            slots.DropDownItems.Add(chooseSlots);
            menu.Items.Add(slots);

            var service = new ToolStripMenuItem("Сервис");
            var restart = new ToolStripMenuItem("Перезагрузить программу");
            restart.Click += delegate { RestartTray(); };
            service.DropDownItems.Add(restart);
            service.DropDownItems.Add(new ToolStripSeparator());
            var history = new ToolStripMenuItem("Открыть историю изменений");
            history.Click += delegate { OpenChangelog(); };
            service.DropDownItems.Add(history);
            var github = new ToolStripMenuItem("Открыть GitHub");
            github.Click += delegate { OpenUrl("https://github.com/akork/scad-renderer"); };
            service.DropDownItems.Add(github);
            menu.Items.Add(service);

            var exit = new ToolStripMenuItem("Выход");
            exit.Click += delegate { ExitTray(); };
            menu.Items.Add(exit);
        }

        List<string> ActiveTasks()
        {
            var result = new List<string>();
            try
            {
                if (!Directory.Exists(progressDir)) return result;
                foreach (var file in Directory.GetFiles(progressDir, "*.json"))
                {
                    var data = ReadJson(file);
                    if (Text(data, "status") != "running") continue;
                    int pid;
                    if (!int.TryParse(Text(data, "pid"), out pid) || pid <= 0) continue;
                    try { Process.GetProcessById(pid); }
                    catch { continue; }
                    string name = Text(data, "name", "рендер");
                    string done = Text(data, "done", "?");
                    string total = Text(data, "total", "?");
                    result.Add(name + " — " + done + "/" + total);
                }
            }
            catch { }
            return result;
        }

        sealed class RecentItem
        {
            public string Name;
            public string Index;
            public DateTime When;
        }

        List<RecentItem> RecentRenders()
        {
            var result = new List<RecentItem>();
            var data = ReadJson(recentPath);
            object rows;
            if (!data.TryGetValue("items", out rows)) return result;
            var array = rows as object[];
            if (array == null) return result;
            foreach (var row in array)
            {
                var map = row as Dictionary<string, object>;
                if (map == null) continue;
                string index = Text(map, "index");
                if (string.IsNullOrEmpty(index) || !File.Exists(index)) continue;
                DateTime when;
                if (!DateTime.TryParse(Text(map, "updated_at"), out when))
                    when = File.GetLastWriteTime(index);
                string name = Text(map, "name", Path.GetFileName(Path.GetDirectoryName(index)));
                result.Add(new RecentItem { Name = name, Index = index, When = when });
            }
            return result.OrderByDescending(x => x.When).Take(8).ToList();
        }

        void UpdateTooltip()
        {
            try
            {
                var tasks = ActiveTasks();
                string text = "SCAD Render " + version;
                if (tasks.Count > 0) text += " — " + tasks.Count + " задач";
                if (text.Length > 63) text = text.Substring(0, 63);
                tray.Text = text;
            }
            catch { }
        }

        static readonly bool TraceEnabled = File.Exists(Path.Combine(Path.GetTempPath(), "scad-open.enable"));

        static void OpenTrace(string text)
        {
            if (!TraceEnabled) return;
            try { File.AppendAllText(Path.Combine(Path.GetTempPath(), "scad-open.log"), DateTime.Now.ToString("HH:mm:ss.fff") + " tray " + text + Environment.NewLine); }
            catch { }
        }



        void ShowRecent()
        {
            OpenTrace("ShowRecent start");
            int anchorTop = 0, anchorX = 0;
            Native.RECT rect;
            if (TryTrayIconRect(out rect))
            {
                anchorTop = rect.Top;
                anchorX = (rect.Left + rect.Right) / 2;
            }
            else
            {
                anchorTop = Cursor.Position.Y - SystemInformation.SmallIconSize.Height / 2;
                anchorX = Cursor.Position.X;
            }

            try
            {
                if (recentForm != null && !recentForm.IsDisposed)
                {
                    recentForm.Close();
                    recentForm = null;
                }
                string index = Path.Combine(stateDir, "library", "index.json");
                OpenTrace("before RecentForm ctor");
                List<string> roots = UiSettings.WatchRoots(appRoot);
                recentForm = new RecentForm(roots[0], index, backend, anchorTop, anchorX, renameIconIndex, roots.ToArray());
                OpenTrace("after RecentForm ctor");
                recentForm.FormClosed += delegate { recentForm = null; };
                OpenTrace("before Show");
                recentForm.Show();
                OpenTrace("after Show");
                recentForm.Activate();
                recentForm.BringToFront();
            }
            catch (Exception ex)
            {
                MessageBox.Show("Не удалось открыть список: " + ex.Message, "SCAD Render",
                    MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        bool TryTrayIconRect(out Native.RECT rect)
        {
            rect = new Native.RECT();
            try
            {
                object window = null;
                uint id = 0;
                foreach (FieldInfo f in typeof(NotifyIcon).GetFields(BindingFlags.NonPublic | BindingFlags.Instance))
                {
                    object value = f.GetValue(tray);
                    if (value == null) continue;
                    if (value.GetType().Name.IndexOf("NativeWindow", StringComparison.OrdinalIgnoreCase) >= 0) window = value;
                    if (f.Name == "id" || f.Name == "_id") id = Convert.ToUInt32(value);
                }
                if (window == null) return false;
                PropertyInfo hp = window.GetType().GetProperty("Handle");
                if (hp == null) return false;
                IntPtr hwnd = (IntPtr)hp.GetValue(window, null);
                if (hwnd == IntPtr.Zero) return false;
                var nid = new Native.NOTIFYICONIDENTIFIER();
                nid.cbSize = (uint)Marshal.SizeOf(typeof(Native.NOTIFYICONIDENTIFIER));
                nid.hWnd = hwnd;
                nid.uID = id;
                return Native.Shell_NotifyIconGetRect(ref nid, out rect) == 0;
            }
            catch { return false; }
        }

        void Launch(string mode, string argument)
        {
            if (!File.Exists(backend)) return;
            try
            {
                var psi = new ProcessStartInfo(backend, mode + " \"" + argument + "\"");
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.WindowStyle = ProcessWindowStyle.Hidden;
                Process.Start(psi);
            }
            catch { }
        }

        void OpenFolder(string folder)
        {
            try { Process.Start("explorer.exe", "\"" + folder + "\""); } catch { }
        }

        void ChooseSlots()
        {
            using (var dialog = new FolderBrowserDialog())
            {
                dialog.Description = "Папка слотов слайсеров";
                dialog.SelectedPath = SlotsRoot;
                if (dialog.ShowDialog() == DialogResult.OK)
                {
                    SlotsRoot = dialog.SelectedPath;
                    OpenFolder(dialog.SelectedPath);
                }
            }
        }

        // --- Папки наблюдения, очистка рендеров, тема списка ---

        static readonly int[] KeepVersionChoices = { 0, 3, 5, 10, 20 };
        static readonly int[] MaxAgeChoices = { 0, 30, 90, 180, 365 };

        sealed class BalloonRequest
        {
            public string Text;
            public ToolTipIcon Icon;
        }

        BalloonRequest pendingBalloon;

        /// <summary>Баллон из фонового потока: его покажет таймер уведомлений в потоке интерфейса.</summary>
        void PostBalloon(string text, ToolTipIcon icon)
        {
            Interlocked.Exchange(ref pendingBalloon, new BalloonRequest { Text = text, Icon = icon });
        }

        /// <summary>
        /// Запускает SCADRenderer.exe в фоне; done вызывается в рабочем потоке с кодом выхода,
        /// stdout и stderr (UTF-8). В done можно только готовить текст и звать PostBalloon.
        /// </summary>
        void RunBackend(string arguments, Action<int, string, string> done)
        {
            if (!File.Exists(backend))
            {
                PostBalloon("Не найден SCADRenderer.exe", ToolTipIcon.Error);
                return;
            }
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    var psi = new ProcessStartInfo(backend, arguments);
                    psi.UseShellExecute = false;
                    psi.CreateNoWindow = true;
                    psi.WindowStyle = ProcessWindowStyle.Hidden;
                    psi.RedirectStandardOutput = true;
                    psi.RedirectStandardError = true;
                    psi.StandardOutputEncoding = new UTF8Encoding(false);
                    psi.StandardErrorEncoding = new UTF8Encoding(false);
                    psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                    psi.EnvironmentVariables["PYTHONUTF8"] = "1";
                    using (Process process = Process.Start(psi))
                    {
                        var output = new StringBuilder();
                        process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e)
                        {
                            if (e.Data != null) lock (output) output.AppendLine(e.Data);
                        };
                        process.BeginOutputReadLine();
                        string error = process.StandardError.ReadToEnd();
                        process.WaitForExit();
                        string text;
                        lock (output) text = output.ToString();
                        if (done != null) done(process.ExitCode, text, error);
                    }
                }
                catch (Exception ex)
                {
                    PostBalloon("Не удалось запустить SCADRenderer.exe: " + ex.Message, ToolTipIcon.Error);
                }
            });
        }

        /// <summary>Аргумент командной строки: слэши перед закрывающей кавычкой удваиваются.</summary>
        static string Quote(string text)
        {
            int trailing = 0;
            while (trailing < text.Length && text[text.Length - 1 - trailing] == '\\') trailing++;
            return "\"" + text.Replace("\"", "") + new string('\\', trailing) + "\"";
        }

        static string FirstLine(string text, string fallback)
        {
            if (text != null)
                foreach (string line in text.Split('\n'))
                    if (line.Trim().Length > 0) return line.Trim();
            return fallback;
        }

        /// <summary>Знак «&amp;» в пункте меню начинал бы горячую клавишу.</summary>
        static string Plain(string text)
        {
            return text.Replace("&", "&&");
        }

        static long Number(Dictionary<string, object> map, string key)
        {
            object value;
            if (!map.TryGetValue(key, out value) || value == null || value is string || value is bool) return 0;
            try { return Convert.ToInt64(value); }
            catch { return 0; }
        }

        static string Plural(long n, string one, string few, string many)
        {
            long mod100 = n % 100;
            long mod10 = n % 10;
            string word = (mod100 >= 11 && mod100 <= 14) ? many
                : mod10 == 1 ? one
                : (mod10 >= 2 && mod10 <= 4) ? few
                : many;
            return n + " " + word;
        }

        /// <summary>«1,2 ГБ», «640 МБ»: так же, как в SCADRenderer.exe cleanup.</summary>
        static string FormatBytes(long count)
        {
            double value = Math.Max(0, count);
            string[] units = { "Б", "КБ", "МБ", "ГБ", "ТБ" };
            int unit = 0;
            while (value >= 1024 && unit < units.Length - 1)
            {
                value /= 1024;
                unit++;
            }
            int digits = (unit == 0 || value >= 100) ? 0 : 1;
            return value.ToString("F" + digits, System.Globalization.CultureInfo.GetCultureInfo("ru-RU")) + " " + units[unit];
        }

        ToolStripMenuItem BuildFoldersMenu()
        {
            List<string> roots = UiSettings.WatchRoots(appRoot);
            var folders = new ToolStripMenuItem("Папки наблюдения (" + roots.Count + ")");
            foreach (string root in roots)
            {
                string folder = root;
                var item = new ToolStripMenuItem(Plain(folder));
                var open = new ToolStripMenuItem("Открыть");
                open.Click += delegate { OpenFolder(folder); };
                item.DropDownItems.Add(open);
                var remove = new ToolStripMenuItem("Убрать из наблюдения");
                remove.Enabled = roots.Count > 1;   // последнюю папку убрать нельзя
                remove.Click += delegate { RemoveWatchFolder(folder); };
                item.DropDownItems.Add(remove);
                folders.DropDownItems.Add(item);
            }
            folders.DropDownItems.Add(new ToolStripSeparator());
            var add = new ToolStripMenuItem("Добавить папку…");
            add.Click += delegate { AddWatchFolder(); };
            folders.DropDownItems.Add(add);
            return folders;
        }

        void AddWatchFolder()
        {
            string folder;
            using (var dialog = new FolderBrowserDialog())
            {
                dialog.Description = "Папка, в которой появляются .scad-файлы";
                dialog.ShowNewFolderButton = false;
                if (dialog.ShowDialog() != DialogResult.OK) return;
                folder = dialog.SelectedPath;
            }
            // Проверку (не диск целиком, не домашняя папка) делает SCADRenderer.exe: правила в одном месте.
            RunBackend("roots add " + Quote(folder), delegate(int code, string output, string error)
            {
                if (code == 0) PostBalloon("Папка добавлена: " + folder, ToolTipIcon.Info);
                else PostBalloon(FirstLine(error, "Эту папку нельзя добавить"), ToolTipIcon.Error);
            });
        }

        void RemoveWatchFolder(string folder)
        {
            RunBackend("roots remove " + Quote(folder), delegate(int code, string output, string error)
            {
                if (code == 0) PostBalloon("Папка больше не наблюдается: " + folder, ToolTipIcon.Info);
                else PostBalloon(FirstLine(error, "Эту папку нельзя убрать"), ToolTipIcon.Error);
            });
        }

        ToolStripMenuItem BuildCleanupMenu()
        {
            var data = UiSettings.Read(appRoot);
            int keep = UiSettings.Int(data, "cleanup_keep_versions", 0);
            int days = UiSettings.Int(data, "cleanup_max_age_days", 0);
            bool keepStl = UiSettings.Bool(data, "cleanup_keep_stl", false);
            bool auto = UiSettings.Bool(data, "cleanup_auto", false);
            var usage = ReadJson(Path.Combine(stateDir, "library", "usage.json"));

            var cleanup = new ToolStripMenuItem("Очистка рендеров");
            string used = usage.ContainsKey("total_bytes")
                ? "Занято рендерами: " + FormatBytes(Number(usage, "total_bytes")) + " в " + Plural(Number(usage, "folders"), "папке", "папках", "папках")
                : "Занято рендерами: пока не посчитано";
            cleanup.DropDownItems.Add(new ToolStripMenuItem(used) { Enabled = false });
            bool active = keep > 0 || days > 0;
            if (!active)
            {
                cleanup.DropDownItems.Add(new ToolStripMenuItem("Очистка выключена") { Enabled = false });
            }
            else
            {
                var parts = new List<string>();
                if (keep > 0) parts.Add("хранить " + Plural(keep, "версию", "версии", "версий"));
                if (days > 0) parts.Add("убирать старше " + Plural(days, "дня", "дней", "дней"));
                cleanup.DropDownItems.Add(new ToolStripMenuItem(string.Join(", ", parts.ToArray()) + (auto ? " · автоматически" : " · вручную")) { Enabled = false });
                if (usage.ContainsKey("reclaimable_bytes"))
                    cleanup.DropDownItems.Add(new ToolStripMenuItem("Можно освободить: " + FormatBytes(Number(usage, "reclaimable_bytes"))
                        + " (" + Plural(Number(usage, "reclaimable_folders"), "версия", "версии", "версий") + ")") { Enabled = false });
            }
            cleanup.DropDownItems.Add(new ToolStripSeparator());

            cleanup.DropDownItems.Add(BuildCountChoices("Хранить последних версий", "cleanup_keep_versions", keep, KeepVersionChoices,
                "Все версии", "{0}"));
            cleanup.DropDownItems.Add(BuildCountChoices("Убирать рендеры старше", "cleanup_max_age_days", days, MaxAgeChoices,
                "Не убирать по возрасту", "{0} дн."));

            var stl = new ToolStripMenuItem("Оставлять STL (убирать только превью)");
            stl.CheckOnClick = true;
            stl.Checked = keepStl;
            stl.Click += delegate { SetCleanupSetting("cleanup_keep_stl", stl.Checked); };
            cleanup.DropDownItems.Add(stl);

            var autoItem = new ToolStripMenuItem("Чистить автоматически в фоне");
            autoItem.CheckOnClick = true;
            autoItem.Checked = auto;
            autoItem.Click += delegate
            {
                if (autoItem.Checked && MessageBox.Show(
                        "Рендеры старых версий будут удаляться в фоне по выбранным правилам. Исходники .scad, самые новые версии моделей и всё, что менялось за последние сутки, не затрагиваются.\n\nВключить автоматическую очистку?",
                        "Очистка рендеров", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) != DialogResult.Yes)
                {
                    autoItem.Checked = false;
                    return;
                }
                SetCleanupSetting("cleanup_auto", autoItem.Checked);
            };
            cleanup.DropDownItems.Add(autoItem);

            cleanup.DropDownItems.Add(new ToolStripSeparator());
            var now = new ToolStripMenuItem("Очистить сейчас…");
            now.Click += delegate { CleanNow(); };
            cleanup.DropDownItems.Add(now);
            return cleanup;
        }

        /// <summary>Варианты числа (0 — «выкл.»); значение, заданное из командной строки, тоже показывается отмеченным.</summary>
        ToolStripMenuItem BuildCountChoices(string title, string key, int current, int[] choices, string zeroText, string format)
        {
            var list = new List<int>(choices);
            if (!list.Contains(current)) list.Add(current);
            list.Sort();
            var menuItem = new ToolStripMenuItem(title);
            foreach (int choice in list)
            {
                int value = choice;
                var item = new ToolStripMenuItem(value == 0 ? zeroText : string.Format(format, value));
                item.Checked = value == current;
                item.Click += delegate { SetCleanupSetting(key, value); };
                menuItem.DropDownItems.Add(item);
            }
            return menuItem;
        }

        /// <summary>Сохраняет настройку очистки и обновляет числа в меню (cleanup --usage пересчитывает usage.json).</summary>
        void SetCleanupSetting(string key, object value)
        {
            UiSettings.Set(appRoot, key, value);
            RunBackend("cleanup --usage", null);
        }

        void CleanNow()
        {
            var data = UiSettings.Read(appRoot);
            bool keepStl = UiSettings.Bool(data, "cleanup_keep_stl", false);
            if (UiSettings.Int(data, "cleanup_keep_versions", 0) <= 0 && UiSettings.Int(data, "cleanup_max_age_days", 0) <= 0)
            {
                MessageBox.Show("Очистка выключена. Выберите, сколько версий хранить или какие рендеры считать старыми, и повторите.",
                    "Очистка рендеров", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            var usage = ReadJson(Path.Combine(stateDir, "library", "usage.json"));
            long bytes = Number(usage, "reclaimable_bytes");
            long versions = Number(usage, "reclaimable_folders");
            string estimate = bytes > 0
                ? "По последней проверке освободится около " + FormatBytes(bytes) + " (" + Plural(versions, "версия", "версии", "версий") + ")."
                : "По последней проверке удалять нечего.";
            string what = keepStl ? "превью (PNG) и галереи старых версий" : "превью, галереи и STL старых версий";
            if (MessageBox.Show(estimate + "\n\nУдаляются " + what + ". Исходники .scad и самые новые версии моделей не затрагиваются.\n\nОчистить сейчас?",
                    "Очистка рендеров", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) != DialogResult.Yes)
                return;
            RunBackend("cleanup --apply --json", delegate(int code, string output, string error)
            {
                if (code != 0 && code != 1)
                {
                    PostBalloon(FirstLine(error, "Очистка не выполнена"), ToolTipIcon.Error);
                    return;
                }
                long freed = 0, folders = 0, failed = 0;
                try
                {
                    var serializer = new JavaScriptSerializer();
                    serializer.MaxJsonLength = int.MaxValue;
                    var result = serializer.Deserialize<Dictionary<string, object>>(output);
                    object applied;
                    var map = result.TryGetValue("applied", out applied) ? applied as Dictionary<string, object> : null;
                    if (map != null)
                    {
                        freed = Number(map, "freed_bytes");
                        folders = Number(map, "folders");
                        failed = Number(map, "failed");
                    }
                }
                catch { }
                string text = folders > 0
                    ? "Освобождено " + FormatBytes(freed) + ": " + Plural(folders, "версия", "версии", "версий")
                    : "Удалять было нечего";
                if (failed > 0) text += ". Не удалось удалить: " + failed;
                PostBalloon(text, failed > 0 ? ToolTipIcon.Warning : ToolTipIcon.Info);
            });
        }

        ToolStripMenuItem BuildThemeMenu()
        {
            var data = UiSettings.Read(appRoot);
            string mode = UiSettings.Text(data, "theme_mode", "auto");
            var themeMenu = new ToolStripMenuItem("Тема списка");
            AddThemeChoice(themeMenu, "Как в Windows", "auto", mode != "light" && mode != "dark");
            AddThemeChoice(themeMenu, "Светлая", "light", mode == "light");
            AddThemeChoice(themeMenu, "Тёмная", "dark", mode == "dark");
            themeMenu.DropDownItems.Add(new ToolStripSeparator());
            var accent = new ToolStripMenuItem("Акцентный цвет Windows");
            accent.CheckOnClick = true;
            accent.Checked = UiSettings.Bool(data, "theme_accent_system", false);
            accent.Click += delegate { UiSettings.Set(appRoot, "theme_accent_system", accent.Checked); };
            themeMenu.DropDownItems.Add(accent);
            return themeMenu;
        }

        void AddThemeChoice(ToolStripMenuItem themeMenu, string title, string mode, bool selected)
        {
            var item = new ToolStripMenuItem(title);
            item.Checked = selected;
            item.Click += delegate { UiSettings.Set(appRoot, "theme_mode", mode); };
            themeMenu.DropDownItems.Add(item);
        }

        void OpenChangelog()
        {
            string local = Path.Combine(appRoot, "CHANGELOG.md");
            if (File.Exists(local))
            {
                try { Process.Start(new ProcessStartInfo(local) { UseShellExecute = true }); return; }
                catch { }
            }
            OpenUrl("https://github.com/akork/scad-renderer/releases");
        }

        void OpenUrl(string url)
        {
            try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); } catch { }
        }

        void StopAppProcesses()
        {
            TrayProcesses.Stop(appRoot, stateDir);
        }

        void RestartTray()
        {
            string exe = Process.GetCurrentProcess().MainModule.FileName;
            tick.Stop();
            StopAppProcesses();
            tray.Visible = false;
            tray.Dispose();
            try { Process.Start(new ProcessStartInfo(exe) { UseShellExecute = true }); } catch { }
            ExitThread();
        }

        void ExitTray()
        {
            tick.Stop();
            try { if (recentForm != null && !recentForm.IsDisposed) recentForm.Close(); } catch { }
            StopAppProcesses();
            tray.Visible = false;
            tray.Dispose();
            ExitThread();
        }
    }

    sealed class RenameIconChoice : Control
    {
        readonly int index;
        bool selected;
        bool hover;

        public RenameIconChoice(int index, bool selected)
        {
            this.index = index;
            this.selected = selected;
            Size = new Size(44, 44);
            Margin = new Padding(2);
            TabStop = false;
            Cursor = Cursors.Hand;
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
            SetStyle(ControlStyles.Selectable, false);
        }

        protected override void OnMouseEnter(EventArgs e) { hover = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { hover = false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.Clear(Color.FromArgb(246, 247, 249));
            Bitmap tile = RenameIcon.GetTile(index, 36);
            e.Graphics.DrawImage(tile, (Width - 36) / 2, (Height - 36) / 2, 36, 36);
            if (selected || hover)
            {
                using (var pen = new Pen(selected ? Theme.Accent : Color.FromArgb(190, Theme.Accent), selected ? 2f : 1f))
                    e.Graphics.DrawRectangle(pen, 1, 1, Width - 3, Height - 3);
            }
        }
    }

    static class Program
    {
        [STAThread]
        static void Main(string[] args)
        {
            try { Native.SetProcessDpiAwarenessContext(new IntPtr(-4)); } catch { }
            try { Native.SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if (args != null && Array.IndexOf(args, "--stop-children") >= 0)
            {
                string root = TrayContext.FindAppRoot();
                TrayProcesses.Stop(root, Path.Combine(root, "scad-variants", "state"));
                return;
            }
            bool created;
            using (var mutex = new Mutex(true, @"Local\ScadTray", out created))
            {
                if (!created) return;
                Application.Run(new TrayContext());
            }
        }
    }
}
