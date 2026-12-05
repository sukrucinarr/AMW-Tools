#pragma once
#include "ExplorerSurvivalState.h"
#include "ExplorerAchievements.h"
#define NOMINMAX
#include <windows.h>
#include "ExplorerAssets.h"
#include "ExplorerMonitors.h"
#include "ExplorerPrompts.h"
#include "ExplorerController.h"
#include "ExplorerPresentation.h"
#include <array>
#include <functional>
class ExplorerMenu {
public:
 ExplorerAchievements achievements;
 bool isolationPlaytest=false;
 bool isolationUnlocked()const{return isolationPlaytest||achievements.campaignCompleted();}
 unsigned achievementIndex=1;
 std::vector<std::filesystem::path> replayFiles;
 unsigned replayIndex=0;
 std::filesystem::path replayDirectory()const{return root/"replays";}
 std::filesystem::path replayScreenshots(const std::filesystem::path& clip)const{return root/"screenshots"/clip.stem();}
 void refreshReplays();
 void showReplays(){refreshReplays();enter("replays");}
 void showStats();
 std::wstring statsSummary()const;
 std::vector<unsigned> unlockedAchievements;
 unsigned unlockedAchievementIndex=0;
 unsigned survivalArena=0;
 unsigned survivalSkulls=0,survivalRunIndex=0;
 std::vector<SurvivalRun> survivalRuns;
 std::filesystem::path survivalHistoryPath()const{return root/"survival_history.txt";}
 enum Command {None,Start,Resume,Load1,Load2,Load3,Save1,Save2,Save3,Display,Quit,Apply,Restart,Weapon0,Weapon1,Weapon2,Weapon3,Weapon4,NextMission,LoadPassword,CheatsChanged,UseBattery,CoopHost,CoopJoin,CoopStart,CoopReady,CoopLeave,CoopCopyInvite,CoopPasteInvite,CoopAdvance,MainMenu,SurvivalStart,ReplayWatch,ReplayScreenshots,QueensRevengeStart,IsolationStart,IsolationContinue,ExterminationSave1,ExterminationSave2,ExterminationSave3,ExterminationLoad1,ExterminationLoad2,ExterminationLoad3,StateSave1,StateSave2,StateSave3,StateLoad1,StateLoad2,StateLoad3};
 bool coopSession=false;bool coopHost=false,coopConnected=false,coopReady=false,coopFinished=false;unsigned coopDifficulty=1,coopMode=0;std::wstring coopStatus,coopScoreText;std::wstring coopAddress=L"127.0.0.1",coopPort=L"27871",coopInvitation;int coopEditing=-1;
 std::vector<ExplorerMonitor> monitors;std::string monitorDevice;void refreshMonitors(){monitors=explorerMonitors();}
 bool usingController=false,playstationPrompts=false;void drawPrompts(HDC dc,int width,int top,double scale,const std::vector<ExplorerPrompt>& prompts)const{explorerDrawPrompts(dc,originalFont,prompts,playstationPrompts,width,top,scale);}
 int continueSlot=-1;std::string continueCode;void refreshContinue();
 // Extermination's own save (decompilation/user/saves/extermination.sav, apart from the story's slots and co-op):
 // the level to continue from (2 or 3), 0 when there is none. Read when its page opens.
 unsigned exterminationSaved=0;void refreshExtermination();
 // Extermination's three save slots (decompilation/user/saves/extermination_slot<n>.sav: the level to play), its own
 // apart from the story's slots and co-op. exterminationGame: an Extermination level is being played (its pause menu
 // saves and loads these slots), exterminationLevel which one.
 bool exterminationGame=false;unsigned exterminationLevel=0;
 std::filesystem::path exterminationSlotPath(unsigned i)const{return root/"decompilation/user/saves"/("extermination_slot"+std::to_string(i+1)+".sav");}
 unsigned exterminationSlotLevel(unsigned i)const;std::wstring exterminationSlot(unsigned i)const;
 void inputCharacter(wchar_t c);void bindController(unsigned button);
 void load(const std::filesystem::path&,const std::filesystem::path& settingsRoot={});
 void showResults(const std::array<unsigned,3>&,bool passed=true,unsigned required=0);bool resultsReady()const;
 void show(bool running);void pauseGame();void close(){open=false;}
 int soundEvent=-1;bool hover(int x,int y,int width,int height);
 Command key(unsigned key);Command click(int x,int y,int width,int height,bool dragging=false);
 // Rows whose value Left/Right steps through (drawn with an arrow either side; clicking an arrow steps it).
 bool adjustable(unsigned row)const;int arrowAt(int x,int y,int width,int height,unsigned row)const;
 void draw(HDC,int width,int height);
 // The automap can be turned by dragging it (mapGrab on the button going down, mapDrag while it moves, mapDragging false
 // when it comes up); mapRotation is the turn in radians, mapBox where it was last drawn.
 bool mapGrab(int x,int y);void mapDrag(int x,int y);bool mapDragging=false;double mapRotation=0,mapDragAngle=0;
 void drawMap(HDC,RECT box,int height)const;mutable RECT mapBox{};
 void drawOriginalText(HDC dc,const std::wstring& text,int x,int y,double scale,unsigned color=0xffffff)const{originalFont.paragraph(dc,text,x,y,scale,color);}
 void persist()const;void defaults();
 std::wstring slot(unsigned)const;
 std::vector<std::wstring> labels()const{return rows();}
 bool performanceDisplay=false;unsigned crosshair=2;   // ExplorerCrosshair::Style: 0 off, 1 static, 2 reactive
 bool damageFlash=false;unsigned brightness=5;
 int contrast=0,gamma=0,highlights=0,midtones=0,shadows=0;   // Graphics > Brightness's page, -10..10 each (ExplorerColorGrade.h)
 bool pictureOpen()const{return open&&page=="picture";}   // the Brightness page: the game shows live behind its panel   // 1-9, 5 = the original
 // The world's brightness curve for a level, as the exponent of a gamma curve (out = in^e, 0..1): 5 is the original
 // (1); 9 lifts the shadows (0.7: near-black 0.05 -> 0.12, mid-grey 0.5 -> 0.62, white stays white); 1 darkens (1.25).
 static float brightnessScale(unsigned level){const int d=int(std::clamp(level,1u,9u))-5;return d<0?1.f-d*.0625f:1.f-d*.075f;}bool hdTextures=false;   // HD textures from a pack under textures/ (ExplorerHdTextures.h), off by default
 bool progressSaved=false;   // saved since this mission's results came up (else Continue asks first)
 bool saveAnywhere=false;   // save states (Options; off by default): the solo campaign only
 bool stateAllowed=false;   // set when pausing: the game in play is the solo campaign
 std::wstring stateSlot(unsigned)const;unsigned hitVibration=2;   // rumble when hurt: 0 off, 1 light (fixed), 2 strong (by the damage)   // a faint red flash over the view when the player is hurt (not in the original)
 bool headphoneAudio=false;unsigned textureFiltering=0;unsigned antialiasing=0;std::vector<unsigned> antialiasingModes{0,2,4,8};
 std::array<unsigned,11> controllerBindings=ExplorerController::DefaultBindings;int controllerListening=-1;bool controllerRumbleTest=false;unsigned controllerSensitivityY=3,controllerVibration=70;
 bool controllerEnabled=true,controllerInvert=false,vsync=false;unsigned controllerSensitivity=3,controllerDeadzone=18,frameLimit=60;
 enum DisplayMode : unsigned {Windowed, Borderless, Fullscreen};
 unsigned displayMode=Windowed;
 bool difficultyLocked=false;bool open=false,hasGame=false,invert=false,sway=false;unsigned difficulty=1,sensitivity=30,sfx=100,music=100,resolution=0,renderQuality=0,renderer=0,fov=70,aspect=0;
 // Slot 8 (Restart) is kept so older settings files still line up, but it is no longer shown or used: the mission is
 // restarted from the pause menu only. Controls rows skip it (bindingAt).
 static constexpr unsigned HiddenBinding=8;unsigned bindingRows()const{return unsigned(bindings.size())-1;}unsigned bindingAt(unsigned row)const{return row<HiddenBinding?row:row+1;}
 // The mouse wheel as two bindable "keys" (codes Windows leaves unassigned). Unbound, the wheel changes weapon.
 static constexpr unsigned WheelUp=0x0E,WheelDown=0x0F;
 bool bound(unsigned key)const{return std::find(bindings.begin(),bindings.end(),key)!=bindings.end();}
 // Translations run longer than the English, so text is fitted rather than left to spill: a menu row's text never
 // gets wider than rowTextLimit (it shrinks a little instead, and the arrows stay inside the row), and the pause
 // list's column widens to its longest label, up to 260 (of 480) lines, shrinking anything longer still.
 static int rowTextLimit(int width,int line){return std::max(1,width*3/4-4*line);}
 int pauseColumn(int height)const;
 bool remapping()const{return listening>=0;}   // a control is waiting for its new key or button
 std::wstring bindingName(unsigned key)const{return keyName(key);}
 std::array<unsigned,13> bindings{'W','S','A','D',VK_SPACE,'E','Q','B',VK_BACK,VK_SHIFT,VK_RBUTTON,'C','R'};   // ... Restart (Backspace), ..., Look (hold), Reload (R)
 // Reload: not in the original (it reloads when a clip runs dry); tops the clip up from a spare one, if not already full.
 // Free look (Options): the mouse and right stick look up and down. Off is the original PC game's way: hold Look and
 // Forward/Back tilt the view, which springs back level when Look is let go.
 // Mouse sensitivity in tenths: 1-100 (0.1-10.0), 30 = 3.0. Steps of 0.1 below 2.0 and 0.5 above, for high-DPI mice.
 static int sensitivityStep(unsigned tenths,int direction){return direction<0?(tenths<=20?-1:-5):(tenths<20?1:5);}
 static std::wstring sensitivityText(unsigned tenths){return std::to_wstring(tenths/10)+L"."+std::to_wstring(tenths%10);}
 bool freeLook=true;bool recordReplays=true;   // Replays page: record each mission and Survival run
 bool reducedPain=false;
 unsigned crtFilter=0;   // Graphics: 0 off, 1 the game, 2 the Auto Mapper, 3 both (ExplorerCrt.h)
 unsigned drawDistance=0;   // Graphics: 0 original, 1 far, 2 farther, 3 farthest (the fade 1, 1.5, 2, 3 times as far)
 static double drawDistanceScale(unsigned level){constexpr double scales[]={1,1.5,2,3};return scales[std::min(level,3u)];}
 bool alwaysRun=false;   // Controls page: run without holding Sprint, which then walks   // Difficulty page: Enemy flinching (see trilogy::original::reducedEnemyPain)
 void deleteReplay(bool all);bool originalWeaponSwitch=false,levelFades=true;
 std::array<unsigned,3> resultPercent{};ULONGLONG resultsStarted{};bool resultsRevealed=false,assessmentPassed=true;unsigned assessmentRequired=0;
 std::wstring controllerName=L"No controller connected";
 // The mission's parts for the Mission page and the pause panel: its title, briefing and objective counts
 // (missionNote is all three together). missionScroll: the briefing's first line shown on the Mission page.
 std::wstring missionTitle,missionBriefing,missionProgress;int missionScroll=0,missionScrollMax=0;
 void scrollMission(int lines){missionScroll=std::clamp(missionScroll+lines,0,std::max(0,missionScrollMax));}
 std::wstring message,missionNote,passwordText,levelPassword;bool cheatsUnlocked=false,godMode=false,infiniteAmmo=false,noClip=false,giveWeapons=false;unsigned startLevel=0;std::array<unsigned,5> ammunition{},reserves{};std::array<bool,5> owned{};unsigned equipped{};unsigned batteries{};unsigned selection=0;std::string page="main";
 unsigned mapWidth=0,mapHeight=0,mapPlayerX=0,mapPlayerZ=0;int mapPlayerYaw=0;bool mapAutoMapper=false;std::vector<unsigned char> mapCells;
 std::filesystem::path root,assets;
private:
 ExplorerFont originalFont;ExplorerModelPreview originalModels;
 struct Image {unsigned width{},height{};std::vector<unsigned> pixels;};std::array<Image,2> images;Image resultsImage;
 std::vector<std::wstring> rows()const;
 std::wstring optionDescription(std::wstring_view label)const;
 void drawSurvivalArena(HDC dc,int width,int top,int height);
 struct ArenaPreview {unsigned width=0,height=0;std::vector<unsigned> pixels;};
 std::array<ArenaPreview,std::size(SurvivalArenaNames)> arenaPreviews;
 int listening=-1;std::vector<std::pair<std::string,unsigned>> history;
 Command activate(unsigned key);int rowAt(int x,int y,int width,int height)const;
 struct Arrows {int left,right,middle,size;};Arrows arrows(int width,int rowTop,int line,int height)const;struct ArrowColumn {std::string page;int width=0,height=0,widest=0;};mutable ArrowColumn arrowColumn;
 void enter(const std::string&);void back();std::wstring keyName(unsigned)const;
};
