#pragma once
#include "ExplorerCoop.h"
#include <windows.h>
#include <filesystem>
#include <fstream>
#include <cstring>
#include <string_view>

// Replays (.atr): a metadata packet, then one packet per 30 Hz tick holding the scene state and the game memory that
// changed since the last tick.
//   ATRPLAY1: [size][checksum][packet], uncompressed, memory in 256-byte blocks (older replays; still played)
//   ATRPLAY2: [stored size][checksum][size][stored bytes], each packet compressed with Windows' XPRESS (Huffman)
//             codec when that is smaller, XORed with the packet before it (so what did not change is zero), and
//             memory in 64-byte runs XORed with the last tick: a small fraction of the size
#include "ExplorerCompression.h"
inline constexpr DWORD ReplayCodec=CompressXpress;   // COMPRESS_ALGORITHM_XPRESS (no per-frame Huffman table: frames are small)

class ExplorerReplay {
public:
    using Writer=trilogy::coop::Writer;
    using Reader=trilogy::coop::Reader;
    static constexpr unsigned Version=2,Hz=30;
    static constexpr std::uint64_t Limit=256ull*1024*1024;
    std::ofstream recording;
    std::ifstream playback;
    std::vector<unsigned char> baseline,packet;
    std::filesystem::path temporary,destination;
    unsigned frames=0;
    std::uint64_t bytes=0;
    bool paused=false;
    unsigned format=2;   // of the replay being played

    ExplorerReplay()=default;ExplorerReplay(const ExplorerReplay&)=delete;ExplorerReplay& operator=(const ExplorerReplay&)=delete;
    ~ExplorerReplay(){if(compressor)CloseCompressor(compressor);if(decompressor)CloseDecompressor(decompressor);}

    // The file's format (1 or 2), or 0 when it isn't a replay.
    static unsigned formatOf(std::istream& file){
        char signature[8]{};
        if(!file.read(signature,8))return 0;
        const std::string_view text(signature,8);
        return text=="ATRPLAY1"?1u:text=="ATRPLAY2"?2u:0u;
    }
    static bool hasPlayback(const std::filesystem::path& path,std::uintmax_t length){
        std::ifstream file(path,std::ios::binary);
        const unsigned version=formatOf(file);
        if(!version)return false;
        const unsigned header=version==1?12:16;
        unsigned size=0;
        std::uintmax_t offset=8;
        // Skip the metadata packet and the first frame. A second frame gives
        // the clip a playback interval.
        for(int packet=0;packet<2;++packet){
            if(!file.read(reinterpret_cast<char*>(&size),sizeof(size))||
               !size||size>trilogy::coop::MaxPacket)return false;
            offset+=header+size;
            if(offset>=length)return false;
            file.seekg(static_cast<std::streamoff>(offset));
        }
        return file.read(reinterpret_cast<char*>(&size),sizeof(size))&&size&&
            size<=trilogy::coop::MaxPacket&&offset+header+size<=length;
    }
    void writeMemory(Writer& frame,std::span<const unsigned char> memory){
        const bool reset=baseline.size()!=memory.size();
        frame.pod(unsigned(reset));
        if(reset)baseline.assign(memory.size(),0);
        constexpr size_t block=64;
        for(size_t begin=0;begin<memory.size();){
            const auto count=std::min(block,memory.size()-begin);
            if(std::memcmp(memory.data()+begin,baseline.data()+begin,count)==0){begin+=count;continue;}
            // neighbouring changed blocks go out as one run
            size_t end=begin+count;
            while(end<memory.size()){
                const auto next=std::min(block,memory.size()-end);
                if(std::memcmp(memory.data()+end,baseline.data()+end,next)==0)break;
                end+=next;
            }
            // each run XORed with the last tick: what did not change in it is zero, which compresses to almost nothing
            frame.pod(unsigned(begin));frame.pod(unsigned(end-begin));
            xored.resize(end-begin);
            for(size_t i=begin;i<end;++i){xored[i-begin]=memory[i]^baseline[i];baseline[i]=memory[i];}
            frame.bytes(xored);
            begin=end;
        }
        frame.pod(~0u);
    }

    // Playback's side of writeMemory: format 2 runs are XORed with the last tick, format 1 runs are the bytes themselves.
    void applyMemory(Reader& frame,size_t expected){
        if(format==1){trilogy::coop::applyDelta(frame,baseline,expected);return;}
        const unsigned reset=frame.pod<unsigned>();
        if(reset>1)throw std::runtime_error("Invalid replay memory");
        if(reset)baseline.assign(expected,0);
        if(baseline.size()!=expected)throw std::runtime_error("Replay memory has no starting frame");
        unsigned previous=0;
        for(;;){
            const auto offset=frame.pod<unsigned>();
            if(offset==~0u)break;
            const auto count=frame.pod<unsigned>();
            if(!count||offset<previous||offset>expected||count>expected-offset)throw std::runtime_error("Invalid replay memory");
            const auto bytes=frame.bytes(count);
            for(unsigned i=0;i<count;++i)baseline[offset+i]^=bytes[i];
            previous=offset+count;
        }
    }
    static std::uint64_t checksum(std::span<const unsigned char> data){
        std::uint64_t hash=1469598103934665603ull;
        for(auto byte:data)hash=(hash^byte)*1099511628211ull;
        return hash;
    }
    void start(const std::filesystem::path& path,const Writer& header){
        finish();
        std::filesystem::create_directories(path.parent_path());
        destination=path;
        temporary=path;temporary+=L".tmp";
        recording.open(temporary,std::ios::binary|std::ios::trunc);
        if(!recording)throw std::runtime_error("Cannot create replay");
        frames=0;bytes=0;previousFrame.clear();
        recording.write("ATRPLAY2",8);
        write(header);
    }
    void write(const Writer& frame){
        const unsigned size=unsigned(frame.data.size());
        const auto hash=checksum(frame.data);
        if(!compressor&&!CreateCompressor(ReplayCodec,nullptr,&compressor))
            throw std::runtime_error("Cannot start replay compression");
        // XORed with the frame before: the scene state that did not change since then is zero
        xored.assign(frame.data.begin(),frame.data.end());
        for(size_t i=0,n=std::min(xored.size(),previousFrame.size());i<n;++i)xored[i]^=previousFrame[i];
        previousFrame.assign(frame.data.begin(),frame.data.end());
        squeezed.resize(size+size/8+1024);
        SIZE_T stored=0;
        const bool packed=size&&Compress(compressor,xored.data(),size,squeezed.data(),squeezed.size(),&stored)&&stored<size;
        const unsigned storedSize=packed?unsigned(stored):size;
        const unsigned char* data=packed?squeezed.data():xored.data();
        recording.write(reinterpret_cast<const char*>(&storedSize),sizeof(storedSize));
        recording.write(reinterpret_cast<const char*>(&hash),sizeof(hash));
        recording.write(reinterpret_cast<const char*>(&size),sizeof(size));
        recording.write(reinterpret_cast<const char*>(data),storedSize);
        bytes+=storedSize+16;
        if(!recording)throw std::runtime_error("Cannot write replay");
    }
    void finish(){
        if(!recording.is_open())return;
        recording.close();
        std::error_code error;
        if(frames>=2&&recording)std::filesystem::rename(temporary,destination,error);
        else std::filesystem::remove(temporary,error);
        frames=0;baseline.clear();
    }
    void abortRecording(){
        recording.close();
        std::error_code error;
        std::filesystem::remove(temporary,error);
        frames=0;baseline.clear();
    }
    void open(const std::filesystem::path& path){
        finish();
        playback.open(path,std::ios::binary);
        format=formatOf(playback);
        if(!format)throw std::runtime_error("Unsupported replay format");
        baseline.clear();previousFrame.clear();paused=false;
    }
    bool read(){
        if(playback.peek()==std::char_traits<char>::eof())return false;
        unsigned stored=0,size=0;
        std::uint64_t hash=0;
        if(!playback.read(reinterpret_cast<char*>(&stored),sizeof(stored))||
           !playback.read(reinterpret_cast<char*>(&hash),sizeof(hash))||
           !stored||stored>trilogy::coop::MaxPacket)throw std::runtime_error("Invalid replay frame");
        size=stored;
        if(format==2&&(!playback.read(reinterpret_cast<char*>(&size),sizeof(size))||!size||size>trilogy::coop::MaxPacket||stored>size))
            throw std::runtime_error("Invalid replay frame");
        packet.resize(size);
        if(stored==size){
            if(!playback.read(reinterpret_cast<char*>(packet.data()),size))throw std::runtime_error("Damaged replay frame");
        }else{
            squeezed.resize(stored);
            if(!playback.read(reinterpret_cast<char*>(squeezed.data()),stored))throw std::runtime_error("Damaged replay frame");
            if(!decompressor&&!CreateDecompressor(ReplayCodec,nullptr,&decompressor))
                throw std::runtime_error("Cannot start replay decompression");
            SIZE_T unpacked=0;
            if(!Decompress(decompressor,squeezed.data(),stored,packet.data(),size,&unpacked)||unpacked!=size)
                throw std::runtime_error("Damaged replay frame");
        }
        if(format==2){for(size_t i=0,n=std::min(packet.size(),previousFrame.size());i<n;++i)packet[i]^=previousFrame[i];previousFrame=packet;}
        if(checksum(packet)!=hash)throw std::runtime_error("Damaged replay frame");
        return true;
    }
private:
    COMPRESSOR_HANDLE compressor{};DECOMPRESSOR_HANDLE decompressor{};
    std::vector<unsigned char> squeezed,xored,previousFrame;
};
