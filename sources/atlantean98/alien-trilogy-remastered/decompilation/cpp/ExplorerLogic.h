#pragma once
#include "ExplorerAssets.h"
#include <functional>
// A pod (kind 32) is long: footX/footZ is its far end, so Use reaches it anywhere along its length, not only at its head.
struct ExplorerPanel {unsigned index{},kind{},rotation{},cell{};int x{},y{},z{};int footX{},footZ{};bool hasFoot=false;};
struct ExplorerLift {unsigned record{},model{},width{},height{},gx{},gz{},threshold{},progress{},flags{},hold{},remaining{};int x{},z{},low{},high{},y{},previous{};bool moving{},targetHigh{},atHigh{};};
namespace trilogy::coop {struct Writer;struct Reader;}
class ExplorerLogic {
public:
    void load(trilogy::original::PlayerControlMemory,ExplorerDoors&,bool rearmGoopPanels=false);
    std::wstring use(trilogy::original::PlayerControlMemory,ExplorerDoors&,int x,int y,int z,int yaw);
    std::wstring tick(trilogy::original::PlayerControlMemory,ExplorerDoors&,int x,int y,int z,bool advance=true);
    bool action(trilogy::original::PlayerControlMemory,ExplorerDoors&,unsigned index,bool usingPanel,unsigned activator=1);
    bool command(trilogy::original::PlayerControlMemory,ExplorerDoors&,unsigned commandIndex);
    bool runAction(trilogy::original::PlayerControlMemory,ExplorerDoors&,unsigned index,bool usingPanel,unsigned activator);
    unsigned playerAction()const{return lastAction;}void playerAction(unsigned value){lastAction=value;}
    void projectile(trilogy::original::PlayerControlMemory,ExplorerDoors&,unsigned);
    unsigned panelAction(trilogy::original::PlayerControlMemory,unsigned index)const;
    // A battery panel (kinds 22, 26) that is already powered runs its action again without another battery. The
    // original's are one-shot (their actions count 1), which can strand a player: 1.4's lift 3 returns by itself
    // after one ride and its battery panel is its only control. The first use still costs the battery.
    bool reusePoweredPanel(trilogy::original::PlayerControlMemory,ExplorerDoors&,unsigned index);
    bool panelOn(trilogy::original::PlayerControlMemory,unsigned index) const;
    std::function<void(unsigned)> sound;
    std::function<bool()> exit;
    std::function<void(unsigned,unsigned)> spawnEnemy;
    std::function<void(unsigned,unsigned)> lightChange,textureChange,triggerPickup;
    std::vector<ExplorerLift> lifts;std::vector<ExplorerPanel> panels;
    void saveState(trilogy::coop::Writer&)const;void loadState(trilogy::coop::Reader&);   // save states (ExplorerSaveState.h)
    std::wstring message;unsigned unsupported{},activated{},collected{};
    // Panels a successful action switched on, for the panel lights (a repeatable lift switch goes straight back off,
    // so its light would never show the press): the renderer takes them and clears the list.
    std::vector<unsigned> pressed;
private:
    bool rearmGoopPanels=false;
    unsigned actions{},commands{},actionCount{},commandCount{},lastAction{};
    std::vector<unsigned> enabled;std::vector<bool> powered,counted;std::vector<unsigned> armed;
    bool runCommands(trilogy::original::PlayerControlMemory,ExplorerDoors&,unsigned,bool,bool);bool reusingPowered=false;
    bool has(trilogy::original::PlayerControlMemory,unsigned action,unsigned opcode,unsigned target)const;
    bool lineOfSight(trilogy::original::PlayerControlMemory,int,int,int,int)const;
    void open(ExplorerDoors&,unsigned);
};
