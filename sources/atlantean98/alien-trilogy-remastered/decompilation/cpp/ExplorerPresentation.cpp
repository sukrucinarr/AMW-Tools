#include "ExplorerPresentation.h"
#include "ExplorerCyrillic.h"
#include "ExplorerLanguage.h"
#include <cmath>
#include <algorithm>
#include <limits>
namespace {bool japanese(wchar_t c){return (c>=0x3000&&c<=0x30ff)||(c>=0x3400&&c<=0x9fff)||(c>=0xff00&&c<=0xffef);}
wchar_t fontCharacter(wchar_t c){if(c==L'—'||c==L'–')return L'-';if(c==L'’'||c==L'‘')return L'\'';if(c==L'“'||c==L'”'||c==L'„'||c==L'«'||c==L'»')return L'"';if(auto latin=explorer_cyrillic::latinLookalike(c))return latin;return c>=32&&c<127?c:L'?';}}
void ExplorerFont::load(const std::filesystem::path& root){glyphOffset=-32;advanceAdjust=0;spaceWidth=8;smallFont=false;auto file=root/"GameData/PS1/CD/GFX/FONT1GFX.BND";ps1Font=std::filesystem::exists(file);atlas.load(ps1Font?file:root/"GameData/PS1/CD/GFX/FONT1GFX.BND",0);glyphHeight=1;for(unsigned c=1;c<95;++c)if(auto r=atlas.rect(c))glyphHeight=std::max(glyphHeight,r->height-(ps1Font?1:0));buildExtra();}
void ExplorerFont::loadSmall(const std::filesystem::path& root){
 auto file=root/"GameData/PS1/CD/LANGUAGE/PNL0GFXU.BND";if(!std::filesystem::exists(file)){load(root);return;}atlas.load(file,0);auto chunks=explorerChunks(file);auto& raw=chunks.at("TP00");auto& pal=chunks.at("CL00");for(auto& [page,pixels]:atlas.pages)for(unsigned i=0;i<pixels.size();++i){unsigned index=(raw[i/2]>>((i&1)*4))&15,offset=4+(48+index)*2,c=pal[offset]|(pal[offset+1]<<8);pixels[i]=(index&&index!=3)?(0xff000000u|((c&31)*255/31<<16)|(((c>>5)&31)*255/31<<8)|((c>>10)&31)*255/31):0;}ps1Font=true;glyphOffset=-9;advanceAdjust=-1;spaceWidth=4;glyphHeight=9;smallFont=true;buildExtra();
}
const ExplorerTextureRect* ExplorerFont::latin(wchar_t c)const{return c>32&&c<127?atlas.rect(unsigned(int(c)+glyphOffset)):nullptr;}
// The Cyrillic letters the atlas lacks, in this font's size, stroke and shading (ExplorerCyrillic.h).
void ExplorerFont::buildExtra(){
 extra.clear();if(!ps1Font)return;auto stem=latin(L'H');if(!stem)return;
 const int capTop=smallFont?0:1,capHeight=smallFont?7:12,lowerTop=smallFont?2:5,gap=smallFont?1:2,spacing=smallFont?1:3;
 const std::vector<int> lowerRows=smallFont?std::vector<int>{0,2,3,4,6}:std::vector<int>{0,1,3,5,6,8,10,11};
 // Shading by row: the original H's stem (the menu font darkens downwards; the small font is flat).
 std::vector<unsigned char> shade(glyphHeight,0);screenGlyphs.clear();for(unsigned y=0;y<glyphHeight&&y+1<stem->height;++y){auto p=atlas.pixel(stem->page,stem->x,stem->y+y);shade[y]=(unsigned char)std::max({p>>16&255,p>>8&255,p&255});}
 if(smallFont){auto p=atlas.pixel(stem->page,stem->x,stem->y);std::fill(shade.begin(),shade.end(),(unsigned char)std::max({p>>16&255,p>>8&255,p&255}));}
 for(unsigned y=0;y<glyphHeight;++y)if(!shade[y]){int best=-1;for(int d=1;d<int(glyphHeight)&&best<0;++d)for(int s:{-d,d}){int t=int(y)+s;if(t>=0&&t<int(glyphHeight)&&shade[t]){best=t;break;}}shade[y]=best<0?(unsigned char)200:shade[best];}
 this->shade=shade;
 auto make=[&](const std::vector<std::string>& rows,int top){Glyph g;int width=0;for(auto& r:rows)width=std::max(width,int(r.size()));g.width=width+gap;g.advance=width+spacing;g.alpha.assign(size_t(g.width)*glyphHeight,0);
  for(size_t i=0;i<rows.size();++i){int y=top+int(i);if(y<0||y>=int(glyphHeight))continue;for(size_t x=0;x<rows[i].size();++x)if(rows[i][x]=='#')g.alpha[y*g.width+x]=shade[y];}return g;};
 // A capital as rows of ink: one of ours, or a Latin capital read from the atlas.
 auto capital=[&](wchar_t c){std::vector<std::string> rows;const auto& shapes=smallFont?explorer_cyrillic::small():explorer_cyrillic::large();
  if(auto it=shapes.find(c);it!=shapes.end()){rows=it->second.rows;if(it->second.top==0)rows.erase(rows.begin(),rows.begin()+(int(rows.size())-capHeight));return rows;}
  if(auto r=latin(c)){for(int y=capTop;y<capTop+capHeight;++y){std::string row;for(unsigned x=0;x+1<r->width;++x){auto p=atlas.pixel(r->page,r->x+x,r->y+y);row+=(p&0xffffff)?'#':'.';}rows.push_back(row);}
   size_t used=0;for(auto& row:rows){auto end=row.find_last_of('#');if(end!=std::string::npos)used=std::max(used,end+1);}for(auto& row:rows)row.resize(used,'.');}
  return rows;};
 for(auto& [c,shape]:smallFont?explorer_cyrillic::small():explorer_cyrillic::large())extra[c]=make(shape.rows,shape.top>=0?shape.top:capTop);
 // Accented Latin letters (German, and the other European languages). The menu font has them past its ASCII glyphs
 // (the European releases' set); their shapes are taken from there and shaded like its other letters. The small font
 // has none: its own letters get the marks (two dots for an umlaut), and ß is drawn here.
 if(!smallFont){
  constexpr std::pair<wchar_t,unsigned> accents[]{{L'â',127},{L'ä',128},{L'ã',129},{L'à',130},{L'ê',131},{L'ë',132},{L'è',133},{L'é',134},{L'ç',135},
   {L'ï',136},{L'î',137},{L'ì',138},{L'í',139},{L'ô',140},{L'ö',141},{L'ò',142},{L'ó',143},{L'û',144},{L'ü',145},{L'ù',146},{L'ú',147},{L'ÿ',148},
   {L'ñ',149},{L'Ç',150},{L'Ä',151},{L'Â',152},{L'É',153},{L'Ö',154},{L'Ü',155},{L'Ñ',156},{L'œ',157},{L'¡',158},{L'¿',159},{L'æ',161},{L'ß',162},{L'á',163}};
  for(auto [c,index]:accents){auto r=atlas.rect(index);if(!r||r->width<2||r->height<2)continue;std::vector<std::string> rows;
   for(unsigned y=0;y+1<r->height&&y<glyphHeight;++y){std::string row;for(unsigned x=0;x+1<r->width;++x){auto px=atlas.pixel(r->page,r->x+x,r->y+y);row+=(px&0xffffff)?'#':'.';}rows.push_back(row);}
   size_t used=0;for(auto& row:rows){auto end=row.find_last_of('#');if(end!=std::string::npos)used=std::max(used,end+1);}if(!used)continue;for(auto& row:rows)row.resize(used,'.');
   extra[c]=make(rows,0);}
 }else{
  auto dots=[&](std::vector<std::string> rows,int top){   // two dots over the letter, its second row dropped to make room when it is a capital
   const size_t width=rows.empty()?0:rows[0].size();std::string mark(width,'.');if(width>=4){mark[1]='#';mark[width-2]='#';}
   if(top==0&&rows.size()>2)rows.erase(rows.begin()+1);else --top;rows.insert(rows.begin(),mark);return make(rows,std::max(0,top));};
  for(auto [c,base]:{std::pair{L'Ä',L'A'},{L'Ö',L'O'},{L'Ü',L'U'}})if(auto rows=capital(base);int(rows.size())>=capHeight)extra[c]=dots(rows,0);
  for(auto [c,base]:{std::pair{L'ä',L'a'},{L'ö',L'o'},{L'ü',L'u'}})if(auto r=latin(base)){std::vector<std::string> rows;
   for(int y=lowerTop;y<capTop+capHeight;++y){std::string row;for(unsigned x=0;x+1<r->width;++x){auto px=atlas.pixel(r->page,r->x+x,r->y+y);row+=(px&0xffffff)?'#':'.';}rows.push_back(row);}
   size_t used=0;for(auto& row:rows){auto end=row.find_last_of('#');if(end!=std::string::npos)used=std::max(used,end+1);}for(auto& row:rows)row.resize(std::max<size_t>(used,4),'.');
   extra[c]=dots(rows,lowerTop);}
  extra[L'ß']=make({".#####.","#.....#","#....#.","#..##..","#....#.","#.....#","#.####."},capTop);
 }
 // Any other accented letter the font lacks (French, Spanish, Italian...): its base letter with the mark drawn over it
 // (under it for the cedilla), at the font's stroke width - two rows of mark over a small letter, one over a capital.
 {
  enum Mark {Acute,Grave,Circumflex,Tilde,Diaeresis,Cedilla};
  struct Composite {wchar_t c,base;Mark mark;};
  static constexpr Composite composites[]{
   {L'á',L'a',Acute},{L'à',L'a',Grave},{L'â',L'a',Circumflex},{L'ã',L'a',Tilde},{L'ä',L'a',Diaeresis},{L'é',L'e',Acute},{L'è',L'e',Grave},{L'ê',L'e',Circumflex},
   {L'ë',L'e',Diaeresis},{L'í',L'i',Acute},{L'ì',L'i',Grave},{L'î',L'i',Circumflex},{L'ï',L'i',Diaeresis},{L'ó',L'o',Acute},{L'ò',L'o',Grave},{L'ô',L'o',Circumflex},
   {L'õ',L'o',Tilde},{L'ö',L'o',Diaeresis},{L'ú',L'u',Acute},{L'ù',L'u',Grave},{L'û',L'u',Circumflex},{L'ü',L'u',Diaeresis},{L'ñ',L'n',Tilde},{L'ç',L'c',Cedilla},
   {L'Á',L'A',Acute},{L'À',L'A',Grave},{L'Â',L'A',Circumflex},{L'Ä',L'A',Diaeresis},{L'É',L'E',Acute},{L'È',L'E',Grave},{L'Ê',L'E',Circumflex},{L'Ë',L'E',Diaeresis},
   {L'Í',L'I',Acute},{L'Ì',L'I',Grave},{L'Î',L'I',Circumflex},{L'Ï',L'I',Diaeresis},{L'Ó',L'O',Acute},{L'Ò',L'O',Grave},{L'Ô',L'O',Circumflex},{L'Ö',L'O',Diaeresis},
   {L'Ú',L'U',Acute},{L'Ù',L'U',Grave},{L'Û',L'U',Circumflex},{L'Ü',L'U',Diaeresis},{L'Ñ',L'N',Tilde},{L'Ç',L'C',Cedilla}};
  const int stroke=smallFont?1:2;
  auto rowsOf=[&](wchar_t base,int from,int to){std::vector<std::string> rows;auto r=latin(base);if(!r)return rows;
   for(int y=from;y<to;++y){std::string row;for(unsigned x=0;x+1<r->width;++x){auto px=atlas.pixel(r->page,r->x+x,r->y+y);row+=(px&0xffffff)?'#':'.';}rows.push_back(row);}
   size_t used=0;for(auto& row:rows){auto end=row.find_last_of('#');if(end!=std::string::npos)used=std::max(used,end+1);}for(auto& row:rows)row.resize(std::max<size_t>(used,3),'.');return rows;};
  for(const auto& [c,base,mark]:composites){
   if(extra.count(c))continue;
   const bool capital=base>=L'A'&&base<=L'Z';
   auto rows=capital?rowsOf(base,capTop,capTop+capHeight):rowsOf(base,lowerTop,capTop+capHeight);if(rows.empty())continue;
   const int w=int(rows[0].size()),mid=w/2-(stroke>1?1:0);
   int top=capital?capTop:lowerTop;
   if(mark==Cedilla){std::string hook(w,'.');for(int i=0;i<stroke;++i)hook[std::clamp(mid+i,0,w-1)]='#';rows.push_back(hook);
    std::string tail(w,'.');for(int i=0;i<stroke;++i)tail[std::clamp(mid-stroke+i,0,w-1)]='#';rows.push_back(tail);extra[c]=make(rows,top);continue;}
   // the mark: two rows over a small letter; over a capital one row, in the row above it (the menu font has one) or in
   // place of its second row (the small font has none)
   const int markRows=capital?1:2;
   std::vector<std::string> marks(markRows,std::string(w,'.'));
   auto set=[&](int row,int column){for(int i=0;i<stroke;++i){int x=std::clamp(column*stroke+i+mid-stroke,0,w-1);if(x>=0&&x<w&&row>=0&&row<markRows)marks[row][x]='#';}};
   switch(mark){
    case Acute:if(markRows==2){set(0,2);set(1,1);}else{set(0,smallFont?3:2);}break;   // a small capital's mark sits right on its top row: kept a pixel clear of a pointed letter (A)
    case Grave:if(markRows==2){set(0,0);set(1,1);}else{set(0,smallFont?-1:0);}break;
    case Circumflex:if(markRows==2){set(0,1);set(1,0);set(1,2);}else{set(0,0);set(0,2);}break;
    case Tilde:if(markRows==2){set(0,1);set(0,2);set(1,0);set(1,1);}else{set(0,0);set(0,1);set(0,2);}break;
    case Diaeresis:for(auto& m:marks)m.assign(w,'.');if(w>=4){for(int i=0;i<stroke;++i){marks[markRows-1][std::min(w-1,1+i)]='#';marks[markRows-1][std::max(0,w-2-i)]='#';}}break;
    default:break;}
   if(capital){if(smallFont){rows.erase(rows.begin()+1);rows.insert(rows.begin(),marks[0]);}else{rows.insert(rows.begin(),marks[0]);top=capTop-1;}}
   else{rows.insert(rows.begin(),marks.begin(),marks.end());top=lowerTop-markRows-(smallFont?0:1);if(!smallFont)rows.insert(rows.begin()+markRows,std::string(w,'.'));}
   extra[c]=make(rows,std::max(0,top));
  }
  // œ Œ æ Æ the font lacks: the two letters joined, sharing a column
  for(auto [c,first,second]:{std::tuple{L'œ',L'o',L'e'},{L'Œ',L'O',L'E'},{L'æ',L'a',L'e'},{L'Æ',L'A',L'E'}}){
   if(extra.count(c))continue;const bool capital=first>=L'A'&&first<=L'Z';const int from=capital?capTop:lowerTop,to=capTop+capHeight;
   auto a=rowsOf(first,from,to),b=rowsOf(second,from,to);if(a.empty()||b.size()!=a.size())continue;
   for(size_t i=0;i<a.size();++i){auto right=b[i].substr(std::min<size_t>(b[i].size(),size_t(stroke)));for(size_t k=0;k<size_t(stroke)&&k<a[i].size();++k)if(b[i][k]=='#')a[i][a[i].size()-stroke+k]='#';a[i]+=right;}
   extra[c]=make(a,from);}
  if(smallFont){   // ¿ and ¡: ? and ! upside down
   for(auto [c,base]:{std::pair{L'¿',L'?'},{L'¡',L'!'}}){auto rows=rowsOf(base,capTop,capTop+capHeight);if(rows.empty())continue;std::reverse(rows.begin(),rows.end());extra[c]=make(rows,capTop);}
  }
 }
 for(wchar_t c=0x430;c<=0x44f;++c){if(explorer_cyrillic::latinLookalike(c))continue;if(smallFont){auto own=explorer_cyrillic::smallLower().find(c);if(own!=explorer_cyrillic::smallLower().end()){extra[c]=make(own->second.rows,lowerTop);continue;}}auto base=explorer_cyrillic::smallCapitalOf(c);if(!base)continue;
  auto rows=capital(base==L'Й'?L'И':base);if(int(rows.size())<capHeight)continue;std::vector<std::string> lower;for(int r:lowerRows)lower.push_back(rows[r]);
  for(size_t r=capHeight;r<rows.size();++r)lower.push_back(rows[r]);   // descenders
  int top=lowerTop;if(c==L'й'){const std::string pad(rows[0].size(),'.');std::string arc=pad,cup=pad;if(arc.size()>=6){arc[1]=arc[arc.size()-2]='#';for(size_t i=2;i+2<cup.size();++i)cup[i]='#';}
   std::vector<std::string> marked{arc,cup};if(!smallFont)marked.push_back(pad);top-=int(marked.size());marked.insert(marked.end(),lower.begin(),lower.end());lower=marked;}
  extra[c]=make(lower,top);}
}
// Japanese glyphs: the menu font's capital height (13 rows, bold, shaded like its letters) or the small font's 9 rows.
int ExplorerFont::screenSize(double scale)const{return std::max(10,int(std::lround((smallFont?9.:13.)*scale)));}
const ExplorerFont::ScreenGlyph& ExplorerFont::screenGlyph(wchar_t c,double scale)const{
 const int size=screenSize(scale);
 if(auto it=screenGlyphs.find({c,size});it!=screenGlyphs.end())return it->second;
 ScreenGlyph glyph;auto dc=CreateCompatibleDC(nullptr);HFONT font=nullptr;
 for(const wchar_t* face:{L"MS Gothic",L"Yu Gothic UI",L"Yu Gothic"}){
  font=CreateFontW(-size,0,0,0,smallFont?FW_NORMAL:FW_BOLD,0,0,0,SHIFTJIS_CHARSET,OUT_DEFAULT_PRECIS,CLIP_DEFAULT_PRECIS,NONANTIALIASED_QUALITY,FF_MODERN,face);
  auto old=SelectObject(dc,font);wchar_t chosen[64]{};GetTextFaceW(dc,64,chosen);SelectObject(dc,old);
  if(std::wstring(chosen)==face)break;DeleteObject(font);font=nullptr;}
 if(font){
  auto old=SelectObject(dc,font);SIZE extent{};GetTextExtentPoint32W(dc,&c,1,&extent);
  glyph.width=std::max<int>(1,extent.cx);glyph.height=std::max<int>(1,extent.cy);glyph.advance=glyph.width;   // full-width glyphs carry their own spacing
  BITMAPINFO info{};info.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);info.bmiHeader.biWidth=glyph.width;info.bmiHeader.biHeight=-glyph.height;info.bmiHeader.biPlanes=1;info.bmiHeader.biBitCount=32;
  void* bits=nullptr;auto bitmap=CreateDIBSection(dc,&info,DIB_RGB_COLORS,&bits,nullptr,0);
  if(bitmap){auto previous=SelectObject(dc,bitmap);SetBkColor(dc,0);SetTextColor(dc,0xffffff);SetBkMode(dc,OPAQUE);TextOutW(dc,0,0,&c,1);GdiFlush();
   const auto* px=static_cast<const unsigned*>(bits);glyph.alpha.resize(size_t(glyph.width)*glyph.height);
   for(int y=0;y<glyph.height;++y){
    // the menu font's shading, row for row
    const unsigned row=shade.empty()?255u:shade[std::min<size_t>(shade.size()-1,size_t((smallFont?0:1)+y*(smallFont?9.:13.)/glyph.height))];
    for(int x=0;x<glyph.width;++x){const unsigned v=px[y*glyph.width+x]&255;glyph.alpha[y*glyph.width+x]=(unsigned char)(smallFont?v:v*row/255);}}
   SelectObject(dc,previous);DeleteObject(bitmap);}
  SelectObject(dc,old);DeleteObject(font);
 }else glyph.advance=size/2;
 DeleteDC(dc);
 return screenGlyphs.emplace(std::pair{c,size},std::move(glyph)).first->second;
}
int ExplorerFont::measure(const std::wstring& text,double scale)const{int x=0;for(auto c:text){if(japanese(c)){x+=screenGlyph(c,scale).advance;continue;}if(auto g=extra.find(c);g!=extra.end()){x+=int(g->second.advance*scale);continue;}c=fontCharacter(c);auto r=latin(c);x+=r?int((r->width+(ps1Font?0:1)+advanceAdjust)*scale):int(spaceWidth*scale);}return x;}
int ExplorerFont::width(const std::wstring& text,double scale)const{return measure(ExplorerLanguage::current().translate(text),scale);}
void ExplorerFont::draw(HDC dc,const std::wstring& text,int x,int y,double scale,unsigned color)const{render(dc,ExplorerLanguage::current().translate(text),x,y,scale,color);}
void ExplorerFont::render(HDC dc,const std::wstring& text,int x,int y,double scale,unsigned color)const{
 int width=std::max(1,measure(text,scale)),height=std::max(1,int(std::ceil(glyphHeight*scale)));std::vector<unsigned> pixels(size_t(width)*height);int offset=0;
 auto put=[&](int px,int py,unsigned alpha){if(offset+px<width&&py<height)pixels[py*width+offset+px]=(alpha<<24)|(((color>>16&255)*alpha/255)<<16)|(((color>>8&255)*alpha/255)<<8)|((color&255)*alpha/255);};
 for(auto c:text){if(japanese(c)){const auto& glyph=screenGlyph(c,scale);const int top=smallFont?0:int(scale);for(int py=0;py<glyph.height&&top+py<height;++py)for(int px=0;px<glyph.width;++px)if(auto a=glyph.alpha[py*glyph.width+px])put(px,top+py,a);offset+=glyph.advance;continue;}if(auto g=extra.find(c);g!=extra.end()){const auto& glyph=g->second;int w=std::max(1,int(glyph.width*scale)),h=std::min(height,std::max(1,int(glyphHeight*scale)));for(int py=0;py<h;++py)for(int px=0;px<w;++px){unsigned gx=std::min(unsigned(glyph.width-1),unsigned(px/scale)),gy=std::min(glyphHeight-1,unsigned(py/scale));if(auto a=glyph.alpha[gy*glyph.width+gx])put(px,py,a);}offset+=int(glyph.advance*scale);continue;}
  c=fontCharacter(c);auto r=latin(c);if(!r){offset+=int(spaceWidth*scale);continue;}int w=std::max(1,int((r->width-(ps1Font?1:0))*scale)),h=std::min(height,std::max(1,int((r->height-(ps1Font?1:0))*scale)));for(int py=0;py<h;++py)for(int px=0;px<w&&offset+px<width;++px){auto pixel=atlas.pixel(r->page,r->x+std::min(r->width-1-(ps1Font?1:0),unsigned(px/scale)),r->y+std::min(r->height-1-(ps1Font?1:0),unsigned(py/scale)));unsigned alpha=std::max({pixel>>16&255,pixel>>8&255,pixel&255});pixels[py*width+offset+px]=(alpha<<24)|(((color>>16&255)*alpha/255)<<16)|(((color>>8&255)*alpha/255)<<8)|((color&255)*alpha/255);}offset+=int((r->width+(ps1Font?0:1)+advanceAdjust)*scale);}
 BITMAPINFO info{};info.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);info.bmiHeader.biWidth=width;info.bmiHeader.biHeight=-height;info.bmiHeader.biPlanes=1;info.bmiHeader.biBitCount=32;void* raw=nullptr;auto bitmap=CreateDIBSection(dc,&info,DIB_RGB_COLORS,&raw,nullptr,0);if(!bitmap)return;std::copy(pixels.begin(),pixels.end(),static_cast<unsigned*>(raw));auto src=CreateCompatibleDC(dc);auto old=SelectObject(src,bitmap);BLENDFUNCTION blend{AC_SRC_OVER,0,255,AC_SRC_ALPHA};AlphaBlend(dc,x,y,width,height,src,0,0,width,height,blend);SelectObject(src,old);DeleteObject(bitmap);DeleteDC(src);
}
void ExplorerFont::paragraph(HDC dc,const std::wstring& original,int x,int y,double scale,unsigned color)const{const auto text=ExplorerLanguage::current().translate(original);size_t from=0;while(from<text.size()){auto to=text.find(L'\n',from);if(to==std::wstring::npos)to=text.size();render(dc,text.substr(from,to-from),x,y,scale,color);y+=std::max(1,int((glyphHeight+2)*scale));from=to+1;}}
int ExplorerFont::box(HDC dc,const std::wstring& original,RECT area,double scale,unsigned color,bool center,int skip)const{
 const auto text=ExplorerLanguage::current().translate(original);
 int saved=SaveDC(dc);IntersectClipRect(dc,area.left,area.top,area.right,area.bottom);const int line=lineHeight(scale);int y=area.top-std::max(0,skip)*line,lines=0;std::wstring current,word;
 auto flush=[&](){++lines;if(y>=area.top&&y<area.bottom)render(dc,current,center?area.left+(area.right-area.left-measure(current,scale))/2:area.left,y,scale,color);y+=line;current.clear();};
 auto add=[&](){if(word.empty())return;auto next=current.empty()?word:current+L" "+word;if(!current.empty()&&measure(next,scale)>area.right-area.left)flush();if(!current.empty())current+=L" ";for(auto c:word){if(!current.empty()&&measure(current+std::wstring(1,c),scale)>area.right-area.left)flush();current+=c;}word.clear();};
 for(auto c:text){if(c==L'\r')continue;if(c==L' '||c==L'\t'||c==L'\n'){add();if(c==L'\n')flush();else if(!current.empty())word=L"";}else word+=c;}add();if(!current.empty())flush();RestoreDC(dc,saved);return lines;
}
void ExplorerModelPreview::load(const std::filesystem::path& root){
 auto decode=[&](const std::filesystem::path& path,std::map<unsigned,Mesh>& output){for(auto& [tag,data]:explorerChunks(path)){if(tag[0]!='M')continue;auto w=[&](size_t p){if(p+2>data.size())throw std::runtime_error("Truncated inventory model");return unsigned(data[p])|(unsigned(data[p+1])<<8);};auto d=[&](size_t p){return w(p)|(w(p+2)<<16);};if(data.size()<20||std::string(data.begin(),data.begin()+4)!="OBJ1")throw std::runtime_error("Invalid inventory model");unsigned fc=d(12),vc=d(16);if(20ull+fc*20ull+vc*8ull!=data.size())throw std::runtime_error("Invalid inventory model extent");Mesh mesh;for(unsigned i=0;i<vc;++i){auto p=20+fc*20+i*8;mesh.vertices.push_back({double(short(w(p))),double(short(w(p+2))),double(short(w(p+4)))});}for(unsigned i=0;i<fc;++i){auto p=20+i*20;Face face{};face.texture=w(p+16);face.flags=data[p+18]&127;for(unsigned j=0;j<4;++j){auto n=int(d(p+j*4));if(n<0&&j==3)face.indices[j]=-1;else{if(n<0||unsigned(n)>=vc)throw std::runtime_error("Inventory model vertex outside bounds");face.indices[j]=n;}}mesh.faces.push_back(face);}output[unsigned(std::stoi(tag.substr(1)))]=std::move(mesh);}};
 decode(root/"GameData/PS1/CD/GFX/PICKMOD.BND",pickups);if(std::filesystem::exists(root/"GameData/PS1/CD/GFX/OPTOBJ.BND"))decode(root/"GameData/PS1/CD/GFX/OPTOBJ.BND",options);pickupArt.load(root/"GameData/PS1/CD/GFX/PICKGFX.BND");if(std::filesystem::exists(root/"GameData/PS1/CD/GFX/OPTGFX.BND"))optionArt.load(root/"GameData/PS1/CD/GFX/OPTGFX.BND");
}
void ExplorerModelPreview::draw(HDC dc,unsigned model,bool option,int left,int top,int width,int height,double angle)const{
 const auto& models=option?options:pickups;auto found=models.find(model);if(found==models.end()||width<1||height<1)return;const auto& mesh=found->second;const auto& atlas=option?optionArt:pickupArt;
 double minx=1e30,miny=1e30,minz=1e30,maxx=-1e30,maxy=-1e30,maxz=-1e30;for(auto v:mesh.vertices){minx=std::min(minx,v.x);maxx=std::max(maxx,v.x);miny=std::min(miny,v.y);maxy=std::max(maxy,v.y);minz=std::min(minz,v.z);maxz=std::max(maxz,v.z);}double cx=(minx+maxx)/2,cy=(miny+maxy)/2,cz=(minz+maxz)/2,radius=std::max(1.,std::sqrt((maxx-minx)*(maxx-minx)+(maxy-miny)*(maxy-miny)+(maxz-minz)*(maxz-minz))/2),distance=radius*3,focal=std::min(width,height)*1.25;
 struct Point{double x,y,z;};std::vector<Point> projected;for(auto v:mesh.vertices){double x=v.x-cx,y=v.y-cy,z=v.z-cz,rx=x*std::cos(angle)+z*std::sin(angle),rz=-x*std::sin(angle)+z*std::cos(angle),ry=y*std::cos(.2)-rz*std::sin(.2);rz=y*std::sin(.2)+rz*std::cos(.2)+distance;projected.push_back({width*.5+rx*focal/rz,height*.5-ry*focal/rz,rz});}
 std::vector<unsigned> pixels(size_t(width)*height);std::vector<double> depth(pixels.size(),1e30);for(auto& face:mesh.faces){auto rect=atlas.rect(face.texture);if(!rect)continue;std::array<std::array<double,2>,4> uv{{{double(rect->x),double(rect->y+rect->height-1)},{double(rect->x+rect->width-1),double(rect->y+rect->height-1)},{double(rect->x+rect->width-1),double(rect->y)},{double(rect->x),double(rect->y)}}};if(face.flags==11)std::swap(uv[0],uv[1]),std::swap(uv[2],uv[3]);for(unsigned tri=1;tri<3;++tri){if(face.indices[tri+1]<0)continue;auto a=projected[face.indices[0]],b=projected[face.indices[tri]],c=projected[face.indices[tri+1]];double area=(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);if(std::abs(area)<.01)continue;int x0=std::max(0,int(std::floor(std::min({a.x,b.x,c.x})))),x1=std::min(width-1,int(std::ceil(std::max({a.x,b.x,c.x})))),y0=std::max(0,int(std::floor(std::min({a.y,b.y,c.y})))),y1=std::min(height-1,int(std::ceil(std::max({a.y,b.y,c.y}))));for(int y=y0;y<=y1;++y)for(int x=x0;x<=x1;++x){double u=((b.x-x)*(c.y-y)-(b.y-y)*(c.x-x))/area,v=((c.x-x)*(a.y-y)-(c.y-y)*(a.x-x))/area,w=1-u-v;if(u<0||v<0||w<0)continue;double z=1/(u/a.z+v/b.z+w/c.z);auto index=y*width+x;if(z>=depth[index])continue;int tx=int((u*uv[0][0]/a.z+v*uv[tri][0]/b.z+w*uv[tri+1][0]/c.z)*z),ty=int((u*uv[0][1]/a.z+v*uv[tri][1]/b.z+w*uv[tri+1][1]/c.z)*z);auto pixel=atlas.pixel(rect->page,tx,ty);if(!(pixel>>24))continue;pixels[index]=pixel;depth[index]=z;}}}
 drawnPixels=0;for(auto pixel:pixels)drawnPixels+=(pixel&0xffffff)!=0;++rendered;BITMAPINFO info{};info.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);info.bmiHeader.biWidth=width;info.bmiHeader.biHeight=-height;info.bmiHeader.biPlanes=1;info.bmiHeader.biBitCount=32;SetDIBitsToDevice(dc,left,top,width,height,0,0,0,height,pixels.data(),&info,DIB_RGB_COLORS);
}
std::wstring ExplorerFont::dump(const std::wstring& letters)const{std::wstring out;for(auto c:letters){if(auto g=extra.find(c);g!=extra.end()){out+=std::wstring(1,c)+L" extra\n";for(unsigned y=0;y<glyphHeight;++y){for(int x=0;x<g->second.width;++x)out+=g->second.alpha[y*g->second.width+x]?L"#":L".";out+=L"\n";}continue;}auto r=c>32&&c<127?atlas.rect(unsigned(int(c)+glyphOffset)):nullptr;out+=std::wstring(1,c)+L" ";if(!r){out+=L"none\n";continue;}out+=std::to_wstring(r->width)+L"x"+std::to_wstring(r->height)+L"\n";for(unsigned y=0;y<r->height;++y){for(unsigned x=0;x<r->width;++x){auto p=atlas.pixel(r->page,r->x+x,r->y+y);unsigned a=std::max({p>>16&255,p>>8&255,p&255});out+=a?wchar_t(L'0'+std::min(9u,a*10/256)):L'.';}out+=L"\n";}}return out;}
void ExplorerFont::dumpRange(HDC dc,unsigned first,unsigned last,int x,int y,double scale)const{int cx=x;for(unsigned i=first;i<=last;++i){auto r=atlas.rect(i);if(!r)continue;for(unsigned yy=0;yy+1<r->height;++yy)for(unsigned xx=0;xx+1<r->width;++xx){auto p=atlas.pixel(r->page,r->x+xx,r->y+yy);unsigned a=std::max({p>>16&255,p>>8&255,p&255});if(a){RECT q{cx+int(xx*scale),y+int(yy*scale),cx+int((xx+1)*scale),y+int((yy+1)*scale)};auto b=CreateSolidBrush(RGB(a,a,a));FillRect(dc,&q,b);DeleteObject(b);}}{auto text=std::to_wstring(i);SetBkMode(dc,TRANSPARENT);SetTextColor(dc,RGB(255,200,0));TextOutW(dc,cx,y+int(17*scale),text.c_str(),int(text.size()));}cx+=std::max(int((r->width+2)*scale),40);if(cx>x+1900){cx=x;y+=int(30*scale);}}}
