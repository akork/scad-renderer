using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;

internal static class PencilIconVariants
{
    private static readonly Color Tile = Color.FromArgb(124, 58, 237);
    private static readonly Color Sheet = Color.FromArgb(32, 24, 48);
    private static readonly Color White = Color.White;
    private static readonly Color Muted = Color.FromArgb(214, 204, 238);

    [STAThread]
    private static void Main()
    {
        string path = System.IO.Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "pencil-icon-variants.png");
        int cellW = 170, cellH = 195, cols = 5, rows = 2;
        using (var bmp = new Bitmap(cols * cellW, rows * cellH))
        using (var g = Graphics.FromImage(bmp))
        {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.AntiAliasGridFit;
            g.Clear(Sheet);
            string[] names = {
                "1 current lines", "2 outline", "3 solid", "4 eraser", "5 vertical",
                "6 flat", "7 sparkle", "8 nib", "9 underline", "10 circle"
            };
            for (int i = 0; i < 10; i++)
            {
                int col = i % cols, row = i / cols;
                float x = col * cellW + 12, y = row * cellH + 12;
                using (var tile = new SolidBrush(Tile)) g.FillRectangle(tile, x, y, cellW - 24, 120);
                using (var label = new Font("Segoe UI", 8.5f))
                using (var lb = new SolidBrush(Muted))
                    g.DrawString(names[i], label, lb, x + 4, y + 126);
                DrawIcon(g, KindFor(i), x + 18, y + 22, 52, White);
                DrawIcon(g, KindFor(i), x + 88, y + 34, 20, White);
            }
            bmp.Save(path, ImageFormat.Png);
        }
        Console.WriteLine(path);
    }

    private enum IconKind { Lines, Outline, Solid, Eraser, Vertical, Flat, Sparkle, Nib, Underline, Circle }

    private static IconKind KindFor(int i) { return (IconKind)i; }

    private static void DrawIcon(Graphics g, IconKind kind, float x, float y, float size, Color color)
    {
        if (kind == IconKind.Lines) { DrawLines(g, x, y, size, color); return; }
        if (kind == IconKind.Nib) { DrawNib(g, x, y, size, color); return; }
        float angle = kind == IconKind.Vertical ? 90f : -45f;
        bool fill = kind == IconKind.Solid || kind == IconKind.Flat;
        bool eraser = kind == IconKind.Eraser;
        if (kind == IconKind.Circle)
        {
            using (var pen = new Pen(color, Math.Max(1.4f, size / 18f)))
                g.DrawEllipse(pen, x + size * .08f, y + size * .08f, size * .84f, size * .84f);
            DrawPencil(g, x + size / 2, y + size / 2, size * .68f, -45, false, false);
            return;
        }
        DrawPencil(g, x + size / 2, y + size / 2, size, angle, fill, eraser);
        if (kind == IconKind.Sparkle)
        {
            float sx = x + size * .78f, sy = y + size * .20f, r = size * .12f;
            using (var pen = new Pen(color, Math.Max(1.2f, size / 20f)))
            {
                g.DrawLine(pen, sx - r, sy, sx + r, sy);
                g.DrawLine(pen, sx, sy - r, sx, sy + r);
                g.DrawLine(pen, sx - r * .6f, sy - r * .6f, sx + r * .6f, sy + r * .6f);
                g.DrawLine(pen, sx - r * .6f, sy + r * .6f, sx + r * .6f, sy - r * .6f);
            }
        }
        if (kind == IconKind.Underline)
        {
            using (var pen = new Pen(color, Math.Max(1.4f, size / 18f)))
                g.DrawLine(pen, x + size * .18f, y + size * .92f, x + size * .82f, y + size * .92f);
        }
    }

    private static void DrawLines(Graphics g, float x, float y, float s, Color color)
    {
        using (var pen = new Pen(color, Math.Max(1.8f, s / 10f)))
        {
            pen.StartCap = LineCap.Round; pen.EndCap = LineCap.Round;
            g.DrawLine(pen, x + s * .22f, y + s * .78f, x + s * .68f, y + s * .32f);
            g.DrawLine(pen, x + s * .32f, y + s * .88f, x + s * .78f, y + s * .42f);
            g.DrawLine(pen, x + s * .22f, y + s * .78f, x + s * .32f, y + s * .88f);
        }
    }

    private static void DrawNib(Graphics g, float x, float y, float s, Color color)
    {
        using (var pen = new Pen(color, Math.Max(1.5f, s / 18f)))
        {
            pen.StartCap = LineCap.Round; pen.EndCap = LineCap.Round;
            PointF[] pts = { new PointF(x + s * .5f, y + s * .08f), new PointF(x + s * .82f, y + s * .82f), new PointF(x + s * .5f, y + s * .62f), new PointF(x + s * .18f, y + s * .82f) };
            g.DrawPolygon(pen, pts);
            g.DrawLine(pen, x + s * .5f, y + s * .34f, x + s * .5f, y + s * .62f);
            g.DrawEllipse(pen, x + s * .44f, y + s * .18f, s * .12f, s * .12f);
        }
    }

    private static void DrawPencil(Graphics g, float cx, float cy, float s, float angle, bool fill, bool eraser)
    {
        GraphicsState state = g.Save();
        g.TranslateTransform(cx, cy);
        g.RotateTransform(angle);
        float half = s * .105f, left = -s * .28f, right = s * .12f, tip = s * .40f;
        PointF[] body = {
            new PointF(left, -half), new PointF(right, -half),
            new PointF(right, half), new PointF(left, half)
        };
        PointF[] point = {
            new PointF(right, -half), new PointF(tip, 0), new PointF(right, half)
        };
        using (var pen = new Pen(White, Math.Max(1.5f, s / 18f)))
        using (var brush = new SolidBrush(White))
        {
            pen.LineJoin = LineJoin.Round; pen.StartCap = LineCap.Round; pen.EndCap = LineCap.Round;
            if (fill)
            {
                g.FillPolygon(brush, body);
                g.FillPolygon(brush, point);
                using (var cut = new Pen(Tile, Math.Max(1f, s / 30f)))
                {
                    g.DrawLine(cut, left + s * .04f, 0, right - s * .01f, 0);
                    g.DrawLine(cut, left + s * .06f, -half, left + s * .06f, half);
                }
            }
            else
            {
                g.DrawPolygon(pen, body);
                g.DrawLine(pen, right, -half, tip, 0);
                g.DrawLine(pen, right, half, tip, 0);
            }
            if (eraser)
            {
                using (var pen2 = new Pen(White, Math.Max(1.2f, s / 22f)))
                    g.DrawLine(pen2, left + s * .08f, -half, left + s * .08f, half);
            }
        }
        g.Restore(state);
    }
}
