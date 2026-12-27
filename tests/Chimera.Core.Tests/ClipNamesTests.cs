using Chimera.Core.Animation;

namespace Chimera.Core.Tests;

public class ClipNamesTests
{
    static readonly ClipNames Names = new(["Velociraptor", "TyrannosaurusRex", "Triceratops", "Spinosaurus_Mirabilis", "Spinosaurus"]);

    [Theory]
    [InlineData("standidle01", "Stand idle 1", "Resting")]
    [InlineData("walk", "Walk", "Moving")]
    [InlineData("walk_aggressive", "Walk, aggressive", "Moving")]
    [InlineData("walktostandl_aggressive", "Walk to stand L, aggressive", "Moving")]
    [InlineData("fightattackaleftin", "Fight attack A left in", "Fighting")]
    [InlineData("huntkilledvelociraptorin", "Hunt killed Velociraptor in", "Hunting")]
    [InlineData("fightfinishbtyrannosaurusrexleft", "Fight finish B TyrannosaurusRex left", "Fighting")]
    [InlineData("eat02_carcassalt", "Eat 2, carcass alt", "Eating and drinking")]
    [InlineData("socialinteractionb_velociraptor_juvenile", "Social interaction B, Velociraptor, juvenile", "Social")]
    [InlineData("surfaceswimidle", "Surface swim idle", "Swimming")]
    [InlineData("hatcheryexit_01", "Hatchery exit, 1", "Other")]
    [InlineData("zebrastripes", "zebrastripes", "Other")]
    public void A_name_is_split_into_words(string name, string label, string group) => Assert.Equal((label, group), Names.Of(name));
}
