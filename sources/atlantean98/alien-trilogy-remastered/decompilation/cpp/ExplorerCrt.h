#pragma once
#include <algorithm>
#include <cmath>
#include <vector>
// The CRT filter (Options > Graphics): a picture multiplied over the finished frame - scanlines at the original's 240
// lines however tall the window, a faint aperture-grille stripe of red, green and blue, and corners darkening as a tube's
// did. Each pixel holds per-channel multipliers (BGRA8, 255 = unchanged), the same for the GPU and the software renderer.
inline std::vector<unsigned> explorerCrtMask(int width,int height){
 std::vector<unsigned> mask(size_t(std::max(1,width))*std::max(1,height));
 const double cx=width*.5,cy=height*.5,reach=cx*cx+cy*cy,lines=240./std::max(1,height);
 std::vector<double> row(size_t(std::max(1,height)));
 for(int y=0;y<height;++y){const double phase=std::fmod((y+.5)*lines,1.);row[size_t(y)]=.62+.38*std::sin(phase*3.14159265358979);}   // dark between lines
 const int triad=std::max(3,int(std::lround(width/640.))*3);   // a stripe triad per 3 pixels, wider on big screens
 for(int y=0;y<height;++y)for(int x=0;x<width;++x){
  const double edge=((x-cx)*(x-cx)+(y-cy)*(y-cy))/reach,shade=row[size_t(y)]*(1-.28*edge*edge);
  const int stripe=(x%triad)*3/triad;double r=.92,g=.92,b=.92;(stripe==0?r:stripe==1?g:b)=1.;
  auto channel=[&](double c){return unsigned(std::clamp(std::lround(255*shade*c),0L,255L));};
  mask[size_t(y)*width+x]=0xff000000u|(channel(r)<<16)|(channel(g)<<8)|channel(b);
 }
 return mask;
}
