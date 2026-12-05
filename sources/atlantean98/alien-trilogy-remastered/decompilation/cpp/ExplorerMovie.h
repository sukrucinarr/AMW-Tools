#pragma once
#define NOMINMAX
#include <windows.h>
#include <filesystem>
#include <fstream>
#include <vector>
#include <algorithm>
#include <cmath>
#include <stdexcept>
#include "ExplorerDisplay.h"
#include "ExplorerCompression.h"
#include "ExplorerStr.h"
inline const char* explorerDeathMovie(unsigned type){constexpr const char* clips[]={"DEATH2","DEATH5","DEATH3","DEATH4","DEATH1","DEATH6"};return clips[std::min(type,5u)];}
class ExplorerMovie {
 // Frames: GameData/PS1/Movies/<name>.STR, the disc's own movie, decoded by the game as it plays (ExplorerStr.h, picture
 // and sound). Older imports (made with FFmpeg) instead have <name>.fmv with <name>.bgrz (each frame LZMS-compressed BGR,
 // with an offset table) or <name>.bgra (raw BGRA frames one after another), and <name>.pcm.
 ExplorerStr str;bool fromStr=false;
 std::vector<std::uint64_t> offsets;std::vector<unsigned char> packed,rgb;DECOMPRESSOR_HANDLE decompressor{};
 std::ifstream file;std::vector<unsigned> pixels;unsigned width=0,height=0,num=0,den=0,frames=0,lastFrame=~0u,durationTicks=0;double elapsed=0;bool playing=false;
public:
 bool open(const std::filesystem::path& path){close();
  {auto disc=path;disc.replace_extension(".STR");std::error_code missing;if(std::filesystem::exists(disc,missing)&&str.load(disc)){width=str.width;height=str.height;num=str.rateNum;den=str.rateDen;frames=str.frameCount();durationTicks=str.sectors;fromStr=true;pixels.resize(size_t(width)*height);elapsed=0;lastFrame=~0u;playing=true;return true;}str=ExplorerStr{};}
  std::ifstream header(path,std::ios::binary);char magic[8];unsigned values[6]{};if(!header.read(magic,8)||std::string(magic,8)!="ATFMV002"||!header.read(reinterpret_cast<char*>(values),24))return false;width=values[0];height=values[1];num=values[2];den=values[3];frames=values[4];durationTicks=values[5];if(!width||width>640||!height||height>480||!num||num>120000||!den||den>10000||!frames||frames>100000||!durationTicks||durationTicks>150*1800)return false;offsets.clear();auto packedVideo=path;packedVideo.replace_extension(".bgrz");if(openPacked(packedVideo)){}else{offsets.clear();file.close();file.clear();auto video=path;video.replace_extension(".bgra");std::error_code error;auto bytes=std::filesystem::file_size(video,error);if(error||bytes!=uint64_t(width)*height*frames*4)return false;file.open(video,std::ios::binary);if(!file)return false;}pixels.resize(size_t(width)*height);elapsed=0;lastFrame=~0u;playing=true;return true;}
 void close(){file.close();file.clear();pixels.clear();offsets.clear();playing=false;fromStr=false;str=ExplorerStr{};}
 // The movie's own sound when it plays from the disc's file (interleaved stereo at audioRate()), else null (a .pcm).
 const std::vector<short>* discAudio()const{return fromStr&&!str.audio.empty()?&str.audio:nullptr;}unsigned audioRate()const{return str.audioRate;}
 ExplorerMovie()=default;ExplorerMovie(const ExplorerMovie&)=delete;ExplorerMovie& operator=(const ExplorerMovie&)=delete;
 ~ExplorerMovie(){if(decompressor)CloseDecompressor(decompressor);}
 bool openPacked(const std::filesystem::path& video){
  std::ifstream in(video,std::ios::binary);char magic[8];unsigned values[4]{};
  if(!in.read(magic,8)||std::string(magic,8)!="ATBGRZ01"||!in.read(reinterpret_cast<char*>(values),16))return false;
  if(values[0]!=width||values[1]!=height||values[2]!=frames||values[3]!=CompressLzms)return false;
  offsets.resize(size_t(frames)+1);if(!in.read(reinterpret_cast<char*>(offsets.data()),offsets.size()*8))return false;
  std::error_code error;const auto bytes=std::filesystem::file_size(video,error);
  for(size_t i=0;i<frames;++i)if(offsets[i]>offsets[i+1]||offsets[i+1]-offsets[i]>uint64_t(width)*height*4)return false;
  if(error||offsets.back()!=bytes)return false;
  if(!decompressor&&!CreateDecompressor(CompressLzms,nullptr,&decompressor))return false;
  file.open(video,std::ios::binary);if(!file)return false;rgb.resize(size_t(width)*height*3);return true;
 }
 unsigned frameCount()const{return frames;}const std::vector<unsigned>& framePixels()const{return pixels;}bool isPacked()const{return !offsets.empty();}
 bool readFrame(unsigned index){
  if(fromStr)return str.decode(index,pixels);
  if(offsets.empty()){file.seekg(uint64_t(index)*width*height*4);return bool(file.read(reinterpret_cast<char*>(pixels.data()),pixels.size()*4));}
  const auto size=size_t(offsets[index+1]-offsets[index]);packed.resize(size);file.seekg(std::streamoff(offsets[index]));
  if(!file.read(reinterpret_cast<char*>(packed.data()),std::streamsize(size)))return false;SIZE_T unpacked=0;
  if(!Decompress(decompressor,packed.data(),size,rgb.data(),rgb.size(),&unpacked)||unpacked!=rgb.size())return false;
  for(size_t i=0;i<pixels.size();++i)pixels[i]=0xff000000u|unsigned(rgb[i*3])|(unsigned(rgb[i*3+1])<<8)|(unsigned(rgb[i*3+2])<<16);
  return true;
 }
 bool active()const{return playing;}
 double time()const{return elapsed;}
 double duration()const{return std::max(double(frames)*den/num,double(durationTicks)/150);}
 unsigned frame()const{return std::min(frames-1,unsigned(elapsed*num/den));}
 void tick(double seconds,bool focused){if(playing&&focused){elapsed+=std::max(0.,seconds);if(elapsed>=duration())playing=false;}}
 void skip(){if(elapsed>=.25)playing=false;}
 void draw(HDC dc,int w,int h){RECT screen{0,0,w,h};FillRect(dc,&screen,static_cast<HBRUSH>(GetStockObject(BLACK_BRUSH)));if(!playing)return;auto current=frame();if(current!=lastFrame){if(!readFrame(current)){playing=false;return;}lastFrame=current;}auto fit=explorerFit(w,h,width,height);   /* as large as the window allows at the movie's own shape (square pixels), never stretched */BITMAPINFO info{};info.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);info.bmiHeader.biWidth=width;info.bmiHeader.biHeight=-int(height);info.bmiHeader.biPlanes=1;info.bmiHeader.biBitCount=32;SetStretchBltMode(dc,COLORONCOLOR);StretchDIBits(dc,fit.x,fit.y,fit.width,fit.height,0,0,width,height,pixels.data(),&info,DIB_RGB_COLORS,SRCCOPY);}
};
