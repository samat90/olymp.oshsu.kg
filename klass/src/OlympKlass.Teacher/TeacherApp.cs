using System.IO;
using System.Net.Http;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OlympKlass.Core.Teacher;

namespace OlympKlass.Teacher;

/// <summary>Teacher mode: a window of its own, the site only for sign-in, data and the introductions.</summary>
public static class TeacherApp
{
    internal static ImageSource? Icon { get; private set; }
    internal static TeacherHost Host { get; private set; } = null!;
    internal static TeacherApi Api { get; private set; } = null!;
    internal static TokenStore Tokens { get; private set; } = null!;

    public static int Run(TeacherHost host)
    {
        Host = host;
        _ = Task.Run(() => TempFiles.CleanOld(TimeSpan.FromDays(1)));
        var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
#pragma warning disable WPF0001
        app.ThemeMode = ThemeMode.Light;
#pragma warning restore WPF0001
        app.Resources.MergedDictionaries.Add(new ResourceDictionary
        {
            Source = new Uri("pack://application:,,,/OlympKlass.Teacher;component/Theme.xaml"),
        });
        if (host.Icon is not null)
        {
            try
            {
                using var s = host.Icon();
                var decoder = new IconBitmapDecoder(s, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
                Icon = decoder.Frames.OrderByDescending(f => f.PixelWidth).First();
            }
            catch { }
        }
        var http = new HttpClient(new SocketsHttpHandler { PooledConnectionLifetime = TimeSpan.FromMinutes(5) });
        Api = new TeacherApi(http, host.Server, host.Version);
        Tokens = new TokenStore(Path.Combine(host.DataDir, "teacher.key"));
        Api.Token = host.PresetToken ?? Tokens.Load();
        app.Startup += (_, _) =>
        {
            if (string.IsNullOrEmpty(Api.Token)) ShowLogin();
            else ShowMain();
        };
        return app.Run();
    }

    internal static void ShowLogin(Window? old = null)
    {
        var w = new LoginWindow();
        w.Closed += (_, _) => { if (Application.Current.Windows.Count == 0) Application.Current.Shutdown(); };
        w.Show();
        old?.Close();
    }

    internal static void ShowMain(Window? old = null)
    {
        var w = new MainWindow();
        // Signing out opens the sign-in window first; closing the main window otherwise ends the program.
        w.Closed += (_, _) =>
        {
            if (!Application.Current.Windows.OfType<LoginWindow>().Any()) Application.Current.Shutdown();
        };
        w.Show();
        old?.Close();
    }

    /// <summary>The key was revoked or expired: back to signing in, every window closed.</summary>
    internal static void SignedOut()
    {
        Tokens.Delete();
        Api.Token = null;
        var windows = Application.Current.Windows.Cast<Window>().ToList();
        var login = new LoginWindow();
        login.Closed += (_, _) => { if (Application.Current.Windows.Count == 0) Application.Current.Shutdown(); };
        login.Show();
        foreach (var w in windows)
        {
            if (w is MainWindow m) m.Detach();
            w.Close();
        }
    }
}
