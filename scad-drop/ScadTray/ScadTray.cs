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
        readonly string helper;
        readonly string stateDir;
        readonly string root;
        readonly string version;
        readonly NotifyIcon tray = new NotifyIcon();
        readonly ContextMenuStrip menu = new ContextMenuStrip();
        readonly System.Windows.Forms.Timer tick = new System.Windows.Forms.Timer();
        readonly string uiSettings;
        readonly string trayState;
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
            helper = Path.Combine(appRoot, "tray", "ScadRecent.exe");
            stateDir = Path.Combine(appRoot, "scad-variants", "state");
            root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads", "Claude");
            uiSettings = Path.Combine(stateDir, "ui-settings.json");
            trayState = Path.Combine(appRoot, "scad-drop", "state", "tray.json");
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
            var guard = new System.Windows.Forms.Timer();
            guard.Interval = 3000;
            guard.Tick += delegate { StopPowerShellTrays(); };
            guard.Start();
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
            catch { return "1.5.0"; }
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

        void StopPowerShellTrays()
        {
            try
            {
                using (var searcher = new ManagementObjectSearcher(
                    "SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name='powershell.exe'"))
                {
                    foreach (ManagementObject item in searcher.Get())
                    {
                        string cmd = Convert.ToString(item["CommandLine"]);
                        if (cmd.IndexOf("scad-tray.ps1", StringComparison.OrdinalIgnoreCase) < 0 &&
                            cmd.IndexOf("tray-host.ps1", StringComparison.OrdinalIgnoreCase) < 0) continue;
                        int pid = Convert.ToInt32(item["ProcessId"]);
                        try { Process.GetProcessById(pid).Kill(); } catch { }
                    }
                }
            }
            catch { }
        }

        void Notify(string text, ToolTipIcon icon = ToolTipIcon.Info)
        {
            try { tray.ShowBalloonTip(2500, "SCAD Render", text, icon); } catch { }
        }

        void DrainNotifications()
        {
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
                var psi = new ProcessStartInfo(backend, "watch-library --root \"" + root + "\"");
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

        void WriteJson(string path, Dictionary<string, object> data)
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                File.WriteAllText(path, new JavaScriptSerializer().Serialize(data), new UTF8Encoding(false));
            }
            catch { }
        }

        string Text(Dictionary<string, object> map, string key, string fallback = "")
        {
            object value;
            return map.TryGetValue(key, out value) && value != null ? value.ToString() : fallback;
        }

        bool AutoOpen
        {
            get
            {
                var data = ReadJson(uiSettings);
                object value;
                return data.TryGetValue("auto_open_results", out value) && value is bool ? (bool)value : true;
            }
            set
            {
                var data = ReadJson(uiSettings);
                data["auto_open_results"] = value;
                WriteJson(uiSettings, data);
                var old = ReadJson(trayState);
                old["auto_open_results"] = value;
                WriteJson(trayState, old);
            }
        }

        string SlotsRoot
        {
            get
            {
                var data = ReadJson(uiSettings);
                object value;
                string text = data.TryGetValue("slots_root", out value) && value != null ? value.ToString() : "";
                if (string.IsNullOrWhiteSpace(text))
                    text = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "slicer-slots");
                return text;
            }
            set
            {
                var data = ReadJson(uiSettings);
                data["slots_root"] = value;
                WriteJson(uiSettings, data);
            }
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

            menu.Items.Add(new ToolStripSeparator());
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
                recentForm = new RecentForm(root, index, backend, anchorTop, anchorX, renameIconIndex);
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
