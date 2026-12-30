using System.Net.Http;
using System.Diagnostics;
using System.Windows;
using OlympKlass.Core.Teacher;

namespace OlympKlass.Teacher;

/// <summary>Signing in through the site: the browser, already signed in there, says «Разрешить»; no password here.</summary>
public partial class LoginWindow : Window
{
    private CancellationTokenSource? _cts;
    private LoginStart? _start;

    public LoginWindow()
    {
        InitializeComponent();
        if (TeacherApp.Icon is not null) { Icon = TeacherApp.Icon; Logo.Source = TeacherApp.Icon; }
        Closed += (_, _) => _cts?.Cancel();
    }

    private async void SignIn_Click(object sender, RoutedEventArgs e)
    {
        Error.Visibility = Visibility.Collapsed;
        SignIn.IsEnabled = false;
        _cts?.Cancel();
        _cts = new CancellationTokenSource();
        var ct = _cts.Token;
        try
        {
            _start = await TeacherApp.Api.StartLoginAsync(Environment.MachineName, ct);
            Code.Text = _start.Code;
            Start.Visibility = Visibility.Collapsed;
            Waiting.Visibility = Visibility.Visible;
            OpenPage();
            var end = DateTime.UtcNow.AddSeconds(Math.Max(60, _start.Expires));
            while (!ct.IsCancellationRequested && DateTime.UtcNow < end)
            {
                await Task.Delay(TimeSpan.FromSeconds(Math.Clamp(_start.Interval, 1, 10)), ct);
                LoginResult r;
                try { r = await TeacherApp.Api.PollLoginAsync(_start.Secret, ct); }
                catch (HttpRequestException) { continue; }
                if (r.State == LoginState.Waiting) continue;
                if (r.State == LoginState.Done && !string.IsNullOrEmpty(r.Token))
                {
                    TeacherApp.Tokens.Save(r.Token);
                    TeacherApp.Api.Token = r.Token;
                    TeacherApp.ShowMain(this);
                    return;
                }
                Fail(r.Error ?? "Вход отменён");
                return;
            }
            if (!ct.IsCancellationRequested) Fail("Код устарел");
        }
        catch (OperationCanceledException) { }
        catch (Exception ex)
        {
            Fail(ex is HttpRequestException ? "Нет связи с сайтом" : ex.Message);
        }
    }

    private void Fail(string text)
    {
        Error.Text = text;
        Error.Visibility = Visibility.Visible;
        Waiting.Visibility = Visibility.Collapsed;
        Start.Visibility = Visibility.Visible;
        SignIn.IsEnabled = true;
    }

    private void OpenPage()
    {
        if (_start is null || TeacherApp.Host.NoBrowser) return;
        if (!Uri.TryCreate(_start.Url, UriKind.Absolute, out var url) || url.Scheme is not ("https" or "http")) return;
        if (!string.Equals(url.Host, new Uri(TeacherApp.Host.Server).Host, StringComparison.OrdinalIgnoreCase)) return;
        try { Process.Start(new ProcessStartInfo(url.ToString()) { UseShellExecute = true })?.Dispose(); } catch { }
    }

    private void Open_Click(object sender, RoutedEventArgs e) => OpenPage();

    private void Cancel_Click(object sender, RoutedEventArgs e)
    {
        _cts?.Cancel();
        Waiting.Visibility = Visibility.Collapsed;
        Start.Visibility = Visibility.Visible;
        SignIn.IsEnabled = true;
    }

    private void About_Click(object sender, RoutedEventArgs e) => AboutWindow.Show(this, TeacherApp.Host.Version);
}
