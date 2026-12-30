using System.Runtime.InteropServices;
using OlympKlass.Helper;
using OlympKlass.Win;

namespace OlympKlass.UiTests;

/// <summary>
/// The Yes/No window of Windows and the lock screen live on another desktop. Capture and input must follow the
/// screen there instead of showing black: this switches to a desktop of its own, paints it red and reads it back.
/// </summary>
public class DesktopTests
{
    [StructLayout(LayoutKind.Sequential)] private struct RECT { public int Left, Top, Right, Bottom; }
    [DllImport("gdi32.dll")] private static extern IntPtr CreateSolidBrush(uint color);
    [DllImport("gdi32.dll")] private static extern bool DeleteObject(IntPtr obj);
    [DllImport("user32.dll")] private static extern int FillRect(IntPtr dc, ref RECT rect, IntPtr brush);

    private static bool IsRed(uint c) => (c & 0xFF) > 200 && ((c >> 8) & 0xFF) < 60 && ((c >> 16) & 0xFF) < 60;

    [Fact]
    public async Task Capture_follows_the_screen_to_another_desktop_and_back()
    {
        if (!OperatingSystem.IsWindows() || Environment.GetEnvironmentVariable("OLYMPKLASS_EXE") is null) return;
        string name = "OlympTest" + Environment.ProcessId;
        IntPtr desk = Native.CreateDesktop(name, IntPtr.Zero, IntPtr.Zero, 0, Native.GENERIC_ALL, IntPtr.Zero);
        Assert.NotEqual(IntPtr.Zero, desk);
        IntPtr home = Native.OpenInputDesktop(0, false, Native.GENERIC_ALL);
        string homeName = DesktopWorker.NameOf(home);
        var log = new List<string>();
        using var worker = new DesktopWorker(m => { lock (log) log.Add(m); });
        using var stop = new CancellationTokenSource();

        uint Pixel() => worker.Run(() =>
        {
            IntPtr dc = Native.GetDC(IntPtr.Zero);
            try { return Native.GetPixel(dc, 200, 200); }
            finally { Native.ReleaseDC(IntPtr.Zero, dc); }
        }).Result;

        Pixel();
        Assert.Equal(homeName, worker.Desktop);

        // Something on the other desktop keeps painting its screen red, as the Yes/No window would draw itself.
        var painter = new Thread(() =>
        {
            Native.SetThreadDesktop(desk);
            IntPtr brush = CreateSolidBrush(0x0000FF);
            var r = new RECT { Left = 0, Top = 0, Right = 400, Bottom = 400 };
            while (!stop.IsCancellationRequested)
            {
                IntPtr dc = Native.GetDC(IntPtr.Zero);
                FillRect(dc, ref r, brush);
                Native.ReleaseDC(IntPtr.Zero, dc);
                Thread.Sleep(50);
            }
            DeleteObject(brush);
        }) { IsBackground = true };
        uint red = 0;
        try
        {
            Assert.True(Native.SwitchDesktop(desk), "switch");
            painter.Start();
            for (int i = 0; i < 50 && !IsRed(red); i++)
            {
                await Task.Delay(100);
                red = Pixel();
            }
            Assert.Equal(name, worker.Desktop);
            Assert.True(IsRed(red), $"pixel {red:X6} on {worker.Desktop}; {string.Join("; ", log)}");
        }
        finally
        {
            stop.Cancel();
            Native.SwitchDesktop(home);
        }
        painter.Join(2000);
        await Task.Delay(300);
        Pixel();
        Assert.Equal(homeName, worker.Desktop);
        Native.CloseDesktop(home);
        Native.CloseDesktop(desk);
    }
}
