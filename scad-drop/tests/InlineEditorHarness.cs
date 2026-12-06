using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Text;
using System.Windows.Forms;

internal static class InlineEditorHarness
{
    [STAThread]
    private static void Main()
    {
        Application.EnableVisualStyles();
        string outDir = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "inline-out");
        Directory.CreateDirectory(outDir);
        string[] names = {
            "Bigger_elephant_rounded_r1.0",
            "HTTPServerBiggerElephant",
            "foo-bar_baz.qux",
            "one two three",
            "r1.0"
        };
        var report = new StringBuilder();
        int index = 0;
        foreach (string name in names)
        {
            using (var form = new Form())
            {
                form.Text = "Inline editor harness";
                form.FormBorderStyle = FormBorderStyle.FixedToolWindow;
                form.StartPosition = FormStartPosition.Manual;
                form.Location = new Point(80, 80);
                form.ClientSize = new Size(760, 34);
                form.TopMost = true;
                var editor = new InlineRenameBox
                {
                    Dock = DockStyle.Fill,
                    TextOffset = 50,
                    Font = SystemFonts.MenuFont,
                    Text = name,
                    ForceCaretVisible = true,
                    CaretColor = Color.Magenta,
                    BackColor = Color.FromArgb(124, 58, 237),
                    ForeColor = Color.White
                };
                form.Controls.Add(editor);
                form.Show();
                editor.Focus();
                editor.SelectAll();
                Application.DoEvents();

                Save(editor, Path.Combine(outDir, string.Format("{0:00}-initial.png", ++index)), name, -1, report);
                editor.SetCaret(name.Length);
                editor.SetSelection(7, Math.Min(9, Math.Max(0, name.Length - 7)));
                Save(editor, Path.Combine(outDir, string.Format("{0:00}-selected-elephant.png", ++index)), name, -2, report);
                editor.SetCaret(name.Length);
                for (int step = 0; step < 4; step++)
                {
                    editor.MoveSubword(-1, false);
                    Application.DoEvents();
                    Save(editor, Path.Combine(outDir, string.Format("{0:00}-left-{1}.png", ++index, step + 1)), name, step + 1, report);
                }

                editor.SelectAll();
                editor.MoveSubword(-1, true);
                Application.DoEvents();
                Save(editor, Path.Combine(outDir, string.Format("{0:00}-shift-left.png", ++index)), name, 9, report);

                editor.SetCaret(0);
                editor.MoveSubword(1, false);
                Application.DoEvents();
                Save(editor, Path.Combine(outDir, string.Format("{0:00}-right-1.png", ++index)), name, 11, report);
                form.Close();
            }
        }
        var undoReport = new StringBuilder();
        using (var form = new Form())
        {
            form.ClientSize = new Size(760, 34);
            var editor = new InlineRenameBox { Dock = DockStyle.Fill, TextOffset = 50, Font = SystemFonts.MenuFont, Text = "Bigger_elephant_rounded_r1.0", ForceCaretVisible = true, CaretColor = Color.Magenta, BackColor = Color.FromArgb(124, 58, 237), ForeColor = Color.White };
            form.Controls.Add(editor);
            form.Show();
            editor.Focus();
            editor.ResetUndo();
            editor.SetSelection(7, 9);
            editor.DeleteSelection();
            undoReport.AppendLine("delete=" + editor.Text);
            editor.Undo();
            undoReport.AppendLine("undo=" + editor.Text + "|caret=" + editor.CaretIndex + "|sel=" + editor.SelectionStart + "," + editor.SelectionLength);
            editor.Redo();
            undoReport.AppendLine("redo=" + editor.Text);
            editor.Text = "Bigger_elephant_rounded_r1.0";
            editor.ResetUndo();
            editor.SetCaret(editor.Text.Length);
            editor.DeleteWordLeft();
            undoReport.AppendLine("word-delete=" + editor.Text);
            editor.Undo();
            undoReport.AppendLine("word-undo=" + editor.Text);
            form.Close();
        }
        File.WriteAllText(Path.Combine(outDir, "undo.txt"), undoReport.ToString(), new UTF8Encoding(false));
        var suggestReport = new StringBuilder();
        using (var form = new Form())
        {
            form.ClientSize = new Size(760, 34);
            var editor = new InlineRenameBox { Dock = DockStyle.Fill, TextOffset = 50, Font = SystemFonts.MenuFont, ForceCaretVisible = true, CaretColor = Color.Magenta, BackColor = Color.FromArgb(124, 58, 237), ForeColor = Color.White };
            form.Controls.Add(editor);
            form.Show();
            editor.Focus();
            var suggestNames = new List<string> { "Beta", "Alpha_two", "Alpha_one" };
            editor.Text = "";
            editor.SetSuggestions(suggestNames);
            editor.SetCaret(0);
            editor.CycleSuggestion(false);
            suggestReport.AppendLine("empty-1=" + editor.Text);
            editor.CycleSuggestion(false);
            suggestReport.AppendLine("empty-2=" + editor.Text);
            editor.SetSuggestions(suggestNames);
            editor.Text = "Alpha";
            editor.SetCaret(5);
            editor.CycleSuggestion(false);
            suggestReport.AppendLine("prefix-1=" + editor.Text);
            editor.CycleSuggestion(false);
            suggestReport.AppendLine("prefix-2=" + editor.Text);
            form.Close();
        }
        File.WriteAllText(Path.Combine(outDir, "suggest.txt"), suggestReport.ToString(), new UTF8Encoding(false));
        File.WriteAllText(Path.Combine(outDir, "report.txt"), report.ToString(), new UTF8Encoding(false));
        Console.WriteLine(outDir);
    }

    private static void Save(InlineRenameBox editor, string path, string name, int action, StringBuilder report)
    {
        using (var bmp = new Bitmap(editor.Width, editor.Height))
        {
            editor.DrawToBitmap(bmp, new Rectangle(0, 0, bmp.Width, bmp.Height));
            bmp.Save(path, ImageFormat.Png);
            int minX = int.MaxValue, maxX = -1;
            for (int y = 0; y < bmp.Height; y++)
            {
                for (int x = 0; x < bmp.Width; x++)
                {
                    Color c = bmp.GetPixel(x, y);
                    if (c.R > 180 && c.B > 180 && c.G < 80)
                    {
                        if (x < minX) minX = x;
                        if (x > maxX) maxX = x;
                    }
                }
            }
            report.AppendLine(string.Format(
                "{0}|name={1}|action={2}|caret={3}|sel={4},{5}|caretPixels={6}..{7}",
                Path.GetFileName(path), name, action,
                editor.CaretIndex, editor.SelectionStart, editor.SelectionLength,
                minX == int.MaxValue ? -1 : minX, maxX));
        }
    }
}
