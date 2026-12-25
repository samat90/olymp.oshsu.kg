using System.ComponentModel;
using System.Runtime.CompilerServices;
using System.Windows.Media;
using OlympKlass.Core.Teacher;

namespace OlympKlass.Teacher;

public abstract class Bindable : INotifyPropertyChanged
{
    public event PropertyChangedEventHandler? PropertyChanged;

    protected bool Set<T>(ref T field, T value, [CallerMemberName] string? name = null)
    {
        if (EqualityComparer<T>.Default.Equals(field, value)) return false;
        field = value;
        PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
        return true;
    }

    protected void Raise(string name) => PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
}

/// <summary>One entry of the list on the left: «Все», «Без группы», a group of one's own or a shared one.</summary>
public sealed class RoomItem : Bindable
{
    private string _name = "";
    private string _count = "";
    private bool _editing;

    public RoomItem(string key) => Key = key;

    /// <summary>"all", "none" or the group's id.</summary>
    public string Key { get; }
    public int? GroupId => int.TryParse(Key, out int id) ? id : null;
    public bool Special => GroupId is null;
    public bool Shared { get; set; }
    public string Owner { get; set; } = "";
    public List<ShareInfo> Share { get; set; } = [];
    public bool Own => GroupId is not null && !Shared;
    public string Note => Shared ? "Общая · " + Owner : "";

    public string Name { get => _name; set => Set(ref _name, value); }
    public string Count { get => _count; set => Set(ref _count, value); }
    public bool Editing { get => _editing; set => Set(ref _editing, value); }
}

/// <summary>One computer's tile.</summary>
public sealed class PcTile : Bindable
{
    private PcInfo _info;
    private ImageSource? _thumb;
    private bool _editing;
    private bool _direct;

    public PcTile(PcInfo info) => _info = info;

    public int Id => _info.Id;
    public PcInfo Info
    {
        get => _info;
        set
        {
            _info = value;
            foreach (var p in new[] { nameof(Name), nameof(Online), nameof(Locked), nameof(Note), nameof(Mine), nameof(Info), nameof(Empty) })
                Raise(p);
        }
    }

    public string Name => _info.Name;
    public bool Online => _info.Online;
    public bool Locked => _info.Locked;
    public bool Mine => _info.Mine;
    public string Note => PcList.Note(_info);

    public ImageSource? Thumb { get => _thumb; set { if (Set(ref _thumb, value)) Raise(nameof(Empty)); } }
    public bool Empty => _thumb is null || !_info.Online;
    public bool Editing { get => _editing; set => Set(ref _editing, value); }
    /// <summary>The small screenshots come straight over the school network, not through the site.</summary>
    public bool Direct { get => _direct; set => Set(ref _direct, value); }
}
