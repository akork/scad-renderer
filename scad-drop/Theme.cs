using System;
using System.Drawing;
using System.IO;
using System.Text.RegularExpressions;

/// <summary>Single application accent, loaded from scad-drop/theme.json.</summary>
static class Theme
{
    public static Color Accent = Color.FromArgb(14, 143, 147);
    public static Color AccentDark = Color.FromArgb(10, 110, 113);
    public static Color AccentSoft = Color.FromArgb(215, 244, 244);

    public static void Load(string appRoot)
    {
        try
        {
            string path = Path.Combine(appRoot, "theme.json");
            if (!File.Exists(path)) return;
            string text = File.ReadAllText(path);
            Match accent = Regex.Match(text, "\"accent\"\\s*:\\s*\"(#[0-9A-Fa-f]{6})\"");
            Match dark = Regex.Match(text, "\"accent_dark\"\\s*:\\s*\"(#[0-9A-Fa-f]{6})\"");
            Match soft = Regex.Match(text, "\"accent_soft\"\\s*:\\s*\"(#[0-9A-Fa-f]{6})\"");
            if (accent.Success) Accent = ColorTranslator.FromHtml(accent.Groups[1].Value);
            if (dark.Success) AccentDark = ColorTranslator.FromHtml(dark.Groups[1].Value);
            if (soft.Success) AccentSoft = ColorTranslator.FromHtml(soft.Groups[1].Value);
        }
        catch { }
    }
}
