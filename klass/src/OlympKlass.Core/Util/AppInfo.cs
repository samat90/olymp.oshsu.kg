namespace OlympKlass.Core.Util;

/// <summary>What «О программе», the setup wizard and «Установка и удаление программ» say about the program.</summary>
public static class AppInfo
{
    public const string Name = "Олимп Класс";
    public const string Author = "Карабаев Самат";
    public const string Publisher = "Ошский государственный университет";
    public const string Department = "Кафедра информационных систем и программирования";
    public const string Site = "https://olymp.oshsu.kg";
    public const string UninstallKey = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\OlympKlass";

    /// <summary>Values of the program's entry in «Приложения» of Windows.</summary>
    public static IReadOnlyDictionary<string, object> UninstallValues(string version, string exe, bool teacher, long sizeBytes)
    {
        int cut = Math.Max(exe.LastIndexOf('\\'), exe.LastIndexOf('/'));
        string dir = cut > 0 ? exe[..cut] : "";
        string uninstall = CommandLine.Quote(exe) + (teacher ? " --uninstall-teacher" : " --uninstall");
        return new Dictionary<string, object>
        {
            ["DisplayName"] = teacher ? Name + " (преподаватель)" : Name,
            ["DisplayVersion"] = version,
            ["Publisher"] = Publisher,
            ["DisplayIcon"] = exe + ",0",
            ["InstallLocation"] = dir,
            ["UninstallString"] = uninstall,
            ["URLInfoAbout"] = Site + "/pc/",
            ["NoModify"] = 1,
            ["NoRepair"] = 1,
            ["EstimatedSize"] = (int)Math.Max(1, sizeBytes / 1024),
        };
    }

    public const string License = """
ЛИЦЕНЗИОННОЕ СОГЛАШЕНИЕ «ОЛИМП КЛАСС»

1. Программа «Олимп Класс» (далее — Программа) предназначена для учебных классов: преподаватель через сайт olymp.oshsu.kg управляет компьютерами, привязанными к его коду.

2. Программа распространяется бесплатно. Её исходный код открыт и входит в проект olymp.oshsu.kg, который распространяется по лицензии GNU Affero General Public License версии 3 (AGPL-3.0).

3. На компьютере ученика Программа работает в фоне и запускается вместе с Windows. Преподаватель, к которому привязан компьютер, может:
   • заблокировать и разблокировать компьютер;
   • отправить сообщение, текст в буфер обмена и файлы (в папку «От учителя» на рабочем столе);
   • видеть уменьшенный снимок экрана, пока у него открыт раздел «Мои компьютеры»;
   • открыть экран компьютера и управлять мышью и клавиатурой.
   Внутри сети школы или университета экран и файлы идут напрямую между компьютерами, сайт только соединяет их.

4. Снимки экрана не сохраняются: сайт держит только последний снимок несколько минут. Файлы, отправленные на компьютеры, удаляются с сайта через 7 дней, журнал действий — через 90 дней.

5. Устанавливая Программу на компьютер ученика, вы подтверждаете, что имеете право управлять этим компьютером, а пользователи компьютера знают о работе Программы.

6. Программа предоставляется «как есть», без каких-либо гарантий. Автор и Ошский государственный университет не отвечают за убытки, связанные с её использованием.

7. Удалить Программу можно в «Параметры → Приложения» Windows. На компьютере ученика для этого нужны права администратора.

Автор: Карабаев Самат
Ошский государственный университет, кафедра информационных систем и программирования
""";
}
