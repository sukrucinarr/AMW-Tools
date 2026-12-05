#pragma once
#define NOMINMAX
#include <windows.h>
#include "ExplorerAssets.h"
class ExplorerFont {
public:
 void load(const std::filesystem::path& root);
 void loadSmall(const std::filesystem::path& root);
 int width(const std::wstring&,double scale)const;
 void paragraph(HDC,const std::wstring&,int x,int y,double scale,unsigned color=0xffffff)const;
 void draw(HDC,const std::wstring&,int x,int y,double scale,unsigned color=0xffffff)const;
 // Wraps text into the box; skip drops that many lines off the top (scrolling). Returns the lines the whole text makes.
 int box(HDC,const std::wstring&,RECT,double scale,unsigned color=0xffffff,bool center=false,int skip=0)const;
 int lineHeight(double scale)const{return std::max(1,int((glyphHeight+2)*scale));}
 void shadow(HDC dc,const std::wstring& text,int x,int y,double scale,unsigned color=0xffffff)const{draw(dc,text,x+std::max(1,int(scale)),y+std::max(1,int(scale)),scale,0);draw(dc,text,x,y,scale,color);}
 bool ps1()const{return ps1Font;}
 std::wstring dump(const std::wstring& letters)const; void dumpRange(HDC,unsigned first,unsigned last,int x,int y,double scale)const;   // development: atlas glyphs by index   // development: each glyph's native pixels as digits 0-9
private:ExplorerTextures atlas;bool ps1Font=false;unsigned glyphHeight=16;int glyphOffset=-32,advanceAdjust=0,spaceWidth=8;
 // Letters the original atlas lacks (Cyrillic, ExplorerCyrillic.h): coverage by row, the width drawn and the advance.
 struct Glyph {int width=0,advance=0;std::vector<unsigned char> alpha;};std::map<wchar_t,Glyph> extra;bool smallFont=false;
 void buildExtra();const ExplorerTextureRect* latin(wchar_t)const;
 // Japanese (kana, kanji, full-width forms): drawn with a Windows font (MS Gothic, else Yu Gothic) at the size the line
 // is drawn on screen, unsmoothed, so it stays readable and sharp; cached per character and size.
 struct ScreenGlyph {int width=0,height=0,advance=0;std::vector<unsigned char> alpha;};
 mutable std::map<std::pair<wchar_t,int>,ScreenGlyph> screenGlyphs;std::vector<unsigned char> shade;
 const ScreenGlyph& screenGlyph(wchar_t,double scale)const;int screenSize(double scale)const;
 int measure(const std::wstring&,double scale)const;void render(HDC,const std::wstring&,int x,int y,double scale,unsigned color)const;
};
class ExplorerModelPreview {
public:
 void load(const std::filesystem::path& root);
 void draw(HDC,unsigned model,bool option,int x,int y,int width,int height,double angle)const;
 unsigned draws()const{return rendered;}unsigned pixels()const{return drawnPixels;}
private:
 struct Vertex{double x,y,z;};struct Face{std::array<int,4> indices;unsigned texture,flags;};struct Mesh{std::vector<Vertex> vertices;std::vector<Face> faces;};
 std::map<unsigned,Mesh> pickups,options;ExplorerTextures pickupArt,optionArt;
 mutable unsigned rendered{},drawnPixels{};
};
