using System.Collections;

namespace Chimera.Core.Parts;

/// <summary>Some of a skeleton's joints.</summary>
public sealed class JointSet(int jointCount) : IEnumerable<int>
{
    readonly bool[] has = new bool[jointCount];

    public bool Contains(int joint) => has[joint];

    internal void Add(int joint) => has[joint] = true;

    internal JointSet With(IEnumerable<JointSet> others)
    {
        var all = new JointSet(has.Length);
        foreach (var joint in others.Prepend(this).SelectMany(set => set)) all.Add(joint);
        return all;
    }

    /// <summary>In the order of the skeleton, so parents come before their children.</summary>
    public IEnumerator<int> GetEnumerator()
    {
        for (var i = 0; i < has.Length; i++)
            if (has[i]) yield return i;
    }

    IEnumerator IEnumerable.GetEnumerator() => GetEnumerator();
}
