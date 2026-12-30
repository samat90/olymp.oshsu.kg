namespace OlympKlass.Core.Teacher;

/// <summary>Ordering and search of the computers the way a class reads them: «ПК-2» before «ПК-10».</summary>
public static class PcList
{
    public static int NaturalCompare(string? a, string? b)
    {
        a ??= "";
        b ??= "";
        int i = 0, j = 0;
        while (i < a.Length && j < b.Length)
        {
            if (char.IsDigit(a[i]) && char.IsDigit(b[j]))
            {
                int si = i, sj = j;
                while (i < a.Length && char.IsDigit(a[i])) i++;
                while (j < b.Length && char.IsDigit(b[j])) j++;
                var na = a[si..i].TrimStart('0');
                var nb = b[sj..j].TrimStart('0');
                if (na.Length != nb.Length) return na.Length.CompareTo(nb.Length);
                int c = string.CompareOrdinal(na, nb);
                if (c != 0) return c;
                continue;
            }
            int cmp = char.ToLowerInvariant(a[i]).CompareTo(char.ToLowerInvariant(b[j]));
            if (cmp != 0) return cmp;
            i++;
            j++;
        }
        return (a.Length - i).CompareTo(b.Length - j);
    }

    /// <summary>Name, pupil, address or Windows: everything a teacher may type to find a computer.</summary>
    public static bool Matches(PcInfo pc, string? query)
    {
        if (string.IsNullOrWhiteSpace(query)) return true;
        foreach (var word in query.Split(' ', StringSplitOptions.RemoveEmptyEntries))
        {
            bool hit = pc.Name.Contains(word, StringComparison.CurrentCultureIgnoreCase) ||
                       pc.User.Contains(word, StringComparison.CurrentCultureIgnoreCase) ||
                       pc.Lan.Contains(word, StringComparison.OrdinalIgnoreCase);
            if (!hit) return false;
        }
        return true;
    }

    public static List<PcInfo> View(IEnumerable<PcInfo> pcs, string? query) =>
        pcs.Where(p => Matches(p, query)).OrderBy(p => p.Name, Comparer<string>.Create(NaturalCompare)).ToList();

    /// <summary>«в сети 3 из 20» on a tab, «3/20» in the side list.</summary>
    public static string Count(int online, int total) => $"{online}/{total}";

    /// <summary>What a tile says under the name: who locked it or who watches it, otherwise the pupil.</summary>
    public static string Note(PcInfo pc)
    {
        if (pc.Update == "manual") return $"версия {pc.Version}: переустановите";
        if (pc.Update.Length > 0 && pc.UpdateError.Length > 0) return "не обновляется: " + pc.UpdateError;
        if (!string.IsNullOrEmpty(pc.LockedBy)) return "заблокировал " + pc.LockedBy;
        if (!string.IsNullOrEmpty(pc.LiveBy)) return "смотрит " + pc.LiveBy;
        if (!pc.Online) return "не в сети";
        return pc.User;
    }
}
