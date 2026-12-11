using System;
using System.Drawing;
using System.Collections.Generic;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

/// <summary>
/// Colors of the recent-files window: the application accent from theme.json, the light or dark
/// scheme of Windows and, optionally, the Windows accent color. Load can be called again: every
/// opening of the list picks up the settings and the Windows theme without a restart.
/// </summary>
static class Theme
{
    static readonly Color BrandAccent = Color.FromArgb(14, 143, 147);
    static readonly Color BrandAccentDark = Color.FromArgb(10, 110, 113);
    static readonly Color BrandAccentSoft = Color.FromArgb(215, 244, 244);

    public static Color Accent = BrandAccent;
    public static Color AccentDark = BrandAccentDark;
    public static Color AccentSoft = BrandAccentSoft;

    // Palette of the list. The light values are the ones the window always had.
    public static bool Dark;
    public static Color Surface = SystemColors.Menu;
    public static Color Text = SystemColors.MenuText;
    public static Color Muted = SystemColors.GrayText;
    public static Color Header = Color.FromArgb(232, 232, 232);
    public static Color HeaderLine = Color.FromArgb(210, 210, 210);
    public static Color Separator = Color.FromArgb(190, 190, 190);
    public static Color RowAlt = Color.FromArgb(247, 247, 247);
    public static Color NumCell = Color.FromArgb(238, 238, 238);
    public static Color EditRow = Color.FromArgb(246, 247, 249);

    /// <summary>
    /// Reads theme.json and the settings theme_mode ("auto", "light", "dark") and
    /// theme_accent_system (true: the accent comes from the Windows personalization).
    /// </summary>
    public static void Load(string appRoot)
    {
        Accent = BrandAccent;
        AccentDark = BrandAccentDark;
        AccentSoft = BrandAccentSoft;
        try
        {
            string path = Path.Combine(appRoot, "theme.json");
            if (File.Exists(path))
            {
                string text = File.ReadAllText(path);
                Match accent = Regex.Match(text, "\"accent\"\\s*:\\s*\"(#[0-9A-Fa-f]{6})\"");
                Match dark = Regex.Match(text, "\"accent_dark\"\\s*:\\s*\"(#[0-9A-Fa-f]{6})\"");
                Match soft = Regex.Match(text, "\"accent_soft\"\\s*:\\s*\"(#[0-9A-Fa-f]{6})\"");
                if (accent.Success) Accent = ColorTranslator.FromHtml(accent.Groups[1].Value);
                if (dark.Success) AccentDark = ColorTranslator.FromHtml(dark.Groups[1].Value);
                if (soft.Success) AccentSoft = ColorTranslator.FromHtml(soft.Groups[1].Value);
            }
        }
        catch { }

        string mode = "auto";
        bool systemAccent = false;
        try
        {
            var settings = UiSettings.Read(appRoot);
            mode = UiSettings.Text(settings, "theme_mode", "auto");
            systemAccent = UiSettings.Bool(settings, "theme_accent_system", false);
        }
        catch { }

        Dark = mode == "dark" || (mode != "light" && WindowsUsesDarkApps());
        ApplyPalette(Dark);

        Color system;
        if (systemAccent && TryWindowsAccent(out system)) SetAccent(system);
        else if (Dark) AccentSoft = Mix(Header, Accent, 0.30f);
    }

    static void ApplyPalette(bool dark)
    {
        if (dark)
        {
            Surface = Color.FromArgb(32, 32, 32);
            Text = Color.FromArgb(242, 242, 242);
            Muted = Color.FromArgb(166, 166, 166);
            Header = Color.FromArgb(45, 45, 45);
            HeaderLine = Color.FromArgb(66, 66, 66);
            Separator = Color.FromArgb(78, 78, 78);
            RowAlt = Color.FromArgb(38, 38, 38);
            NumCell = Color.FromArgb(27, 27, 27);
            EditRow = Color.FromArgb(44, 44, 46);
        }
        else
        {
            Surface = SystemColors.Menu;
            Text = SystemColors.MenuText;
            Muted = SystemColors.GrayText;
            Header = Color.FromArgb(232, 232, 232);
            HeaderLine = Color.FromArgb(210, 210, 210);
            Separator = Color.FromArgb(190, 190, 190);
            RowAlt = Color.FromArgb(247, 247, 247);
            NumCell = Color.FromArgb(238, 238, 238);
            EditRow = Color.FromArgb(246, 247, 249);
        }
    }

    /// <summary>The apps of Windows use the dark scheme (Settings, Personalization, Colors).</summary>
    static bool WindowsUsesDarkApps()
    {
        try
        {
            object value = Microsoft.Win32.Registry.GetValue(
                @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 1);
            return value is int && (int)value == 0;
        }
        catch { return false; }
    }

    /// <summary>The accent color of Windows: DWORD AccentColor in the DWM key, stored as 0xAABBGGRR.</summary>
    static bool TryWindowsAccent(out Color color)
    {
        color = Color.Empty;
        try
        {
            object value = Microsoft.Win32.Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\DWM", "AccentColor", null);
            if (value is int)
            {
                uint abgr = unchecked((uint)(int)value);
                color = Color.FromArgb((int)(abgr & 0xFF), (int)((abgr >> 8) & 0xFF), (int)((abgr >> 16) & 0xFF));
                return true;
            }
        }
        catch { }
        return false;
    }

    /// <summary>
    /// The accent is used as text on the window background and as a fill under white text, so
    /// its luminance is pulled into a band where both stay readable.
    /// </summary>
    static void SetAccent(Color system)
    {
        Color fitted = FitLuminance(system, Dark ? 0.15 : 0.06, Dark ? 0.30 : 0.25);
        Accent = fitted;
        AccentDark = Mix(fitted, Color.Black, 0.25f);
        AccentSoft = Dark ? Mix(Header, fitted, 0.30f) : Mix(Color.White, fitted, 0.16f);
    }

    static Color FitLuminance(Color color, double min, double max)
    {
        for (int i = 0; i < 40; i++)
        {
            double l = Luminance(color);
            if (l > max) color = Mix(color, Color.Black, 0.06f);
            else if (l < min) color = Mix(color, Color.White, 0.06f);
            else break;
        }
        return color;
    }

    /// <summary>Relative luminance as defined by WCAG.</summary>
    public static double Luminance(Color color)
    {
        return 0.2126 * Linear(color.R) + 0.7152 * Linear(color.G) + 0.0722 * Linear(color.B);
    }

    static double Linear(byte channel)
    {
        double c = channel / 255.0;
        return c <= 0.03928 ? c / 12.92 : Math.Pow((c + 0.055) / 1.055, 2.4);
    }

    /// <summary>from + (to - from) * amount, per channel.</summary>
    public static Color Mix(Color from, Color to, float amount)
    {
        amount = Math.Max(0f, Math.Min(1f, amount));
        return Color.FromArgb(
            (int)Math.Round(from.R + (to.R - from.R) * amount),
            (int)Math.Round(from.G + (to.G - from.G) * amount),
            (int)Math.Round(from.B + (to.B - from.B) * amount));
    }
}


/// <summary>
/// scad-variants/state/ui-settings.json: the settings file shared with the Python side.
/// Every write merges one key and leaves the others as they are.
/// </summary>
static class UiSettings
{
    public static string PathFor(string appRoot)
    {
        return Path.Combine(appRoot, "scad-variants", "state", "ui-settings.json");
    }

    public static string DefaultRoot()
    {
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads", "Claude");
    }

    public static Dictionary<string, object> Read(string appRoot)
    {
        try
        {
            string path = PathFor(appRoot);
            if (File.Exists(path))
            {
                var data = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(path));
                if (data != null) return data;
            }
        }
        catch { }
        return new Dictionary<string, object>();
    }

    /// <summary>Sets one key (null removes it); the file is replaced atomically.</summary>
    public static void Set(string appRoot, string key, object value)
    {
        try
        {
            string path = PathFor(appRoot);
            var data = Read(appRoot);
            if (value == null) data.Remove(key);
            else data[key] = value;
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            string temp = path + "." + Guid.NewGuid().ToString("N").Substring(0, 8) + ".tmp";
            File.WriteAllText(temp, new JavaScriptSerializer().Serialize(data), new UTF8Encoding(false));
            if (File.Exists(path)) File.Replace(temp, path, null);
            else File.Move(temp, path);
        }
        catch { }
    }

    public static string Text(Dictionary<string, object> data, string key, string fallback)
    {
        object value;
        return data.TryGetValue(key, out value) && value is string ? (string)value : fallback;
    }

    public static int Int(Dictionary<string, object> data, string key, int fallback)
    {
        object value;
        if (!data.TryGetValue(key, out value) || value == null || value is bool || value is string) return fallback;
        try { return Convert.ToInt32(value); }
        catch { return fallback; }
    }

    public static bool Bool(Dictionary<string, object> data, string key, bool fallback)
    {
        object value;
        return data.TryGetValue(key, out value) && value is bool ? (bool)value : fallback;
    }

    /// <summary>Folders the watcher scans; Downloads\Claude when none is configured.</summary>
    public static List<string> WatchRoots(string appRoot)
    {
        var result = new List<string>();
        object raw;
        var rows = Read(appRoot).TryGetValue("watch_roots", out raw) && !(raw is string)
            ? raw as System.Collections.IEnumerable : null;
        if (rows != null)
        {
            foreach (object row in rows)
            {
                string text = row as string;
                if (string.IsNullOrWhiteSpace(text) || !Directory.Exists(text)) continue;
                if (!result.Contains(text, StringComparer.OrdinalIgnoreCase)) result.Add(text);
            }
        }
        if (result.Count == 0) result.Add(DefaultRoot());
        return result;
    }
}
