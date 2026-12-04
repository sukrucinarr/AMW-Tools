import os, sys, subprocess, json, re
from datetime import datetime

def extract_video_content(video_path, output_dir=None, interval=30, lang="chi_sim+eng"):
    video_path = os.path.abspath(video_path)
    if not os.path.exists(video_path):
        print(f"Error: Video not found: {video_path}")
        return None
    
    base_name = os.path.splitext(os.path.basename(video_path))[0]
    if output_dir is None:
        output_dir = os.path.dirname(video_path)
    
    frames_dir = os.path.join(output_dir, base_name + "_frames")
    os.makedirs(frames_dir, exist_ok=True)
    
    # Get video info
    info = {}
    try:
        r = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                           "-show_format", "-show_streams", video_path],
                          capture_output=True, text=True, timeout=30)
        j = json.loads(r.stdout)
        d = float(j.get("format", {}).get("duration", 0))
        s = int(j.get("format", {}).get("size", 0))
        vs = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"), {})
        a = next((s for s in j.get("streams", []) if s.get("codec_type") == "audio"), {})
        fps = vs.get("r_frame_rate", "N/A")
        if "/" in fps:
            try: fps = round(eval(fps), 1)
            except: pass
        info = {
            "duration": f"{int(d//60):02d}:{int(d%60):02d}",
            "seconds": int(d),
            "size": f"{s/1024/1024:.1f} MB",
            "width": vs.get("width", "N/A"),
            "height": vs.get("height", "N/A"),
            "fps": fps,
            "vcodec": vs.get("codec_name", "N/A"),
            "acodec": a.get("codec_name", "N/A"),
        }
    except Exception as e:
        print(f"Warning: could not get video info: {e}")
    
    # Extract frames
    duration = info.get("seconds", 0) or 600
    frame_count = 0
    for t in range(0, duration + 1, interval):
        frame_name = f"frame_{frame_count:03d}_{t}s.jpg"
        frame_path = os.path.join(frames_dir, frame_name)
        if not os.path.exists(frame_path):
            subprocess.run(["ffmpeg", "-y", "-ss", str(t), "-i", video_path,
                           "-vframes", "1", "-q:v", "2", frame_path],
                          capture_output=True, timeout=60)
        frame_count += 1
    
    frames = sorted([f for f in os.listdir(frames_dir) if f.endswith((".jpg", ".png"))])
    print(f"Extracted {len(frames)} frames")
    
    # OCR frames
    tess = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    ocr_results = []
    for ff in frames:
        fp = os.path.join(frames_dir, ff)
        try:
            r = subprocess.run([tess, fp, "stdout", "-l", lang, "--psm", "6"],
                             capture_output=True, timeout=30)
            t = r.stdout.decode("utf-8", errors="replace").strip()
            if not t or len(t) < 3:
                r = subprocess.run([tess, fp, "stdout", "-l", lang, "--psm", "3"],
                                 capture_output=True, timeout=30)
                t = r.stdout.decode("utf-8", errors="replace").strip()
            ocr_results.append((ff, t.strip()))
        except Exception as e:
            ocr_results.append((ff, ""))
    
    good = len([t for _, t in ocr_results if len(t) > 5])
    print(f"OCR complete: {good}/{len(frames)} frames with text")
    
    # Generate MD
    md_path = os.path.join(output_dir, base_name + ".md")
    L = []
    L.append("---")
    L.append(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    L.append(f"来源文件: {os.path.basename(video_path)}")
    L.append(f"视频时长: {info.get('duration', 'N/A')}")
    L.append(f"帧间隔: {interval}s")
    L.append(f"OCR语言: {lang}")
    L.append("---")
    L.append("")
    L.append(f"# {base_name}")
    L.append("")
    L.append("## 基本信息")
    L.append("| 属性 | 值 |")
    L.append("|---|---|")
    L.append(f"| 文件名 | {os.path.basename(video_path)} |")
    L.append(f"| 文件大小 | {info.get('size', 'N/A')} |")
    L.append(f"| 时长 | {info.get('duration', 'N/A')} |")
    L.append(f"| 分辨率 | {info.get('width', 'N/A')}x{info.get('height', 'N/A')} |")
    L.append(f"| 帧率 | {info.get('fps', 'N/A')} |")
    L.append(f"| 视频编码 | {info.get('vcodec', 'N/A')} |")
    L.append(f"| 音频编码 | {info.get('acodec', 'N/A')} |")
    L.append("")
    L.append("## 画面帧与文字识别")
    L.append("")
    for ff, t in ocr_results:
        m = re.search(r"frame_\d+_(\d+)s", ff)
        ts = f"{int(m.group(1))//60:02d}:{int(m.group(1))%60:02d}" if m else ff
        L.append(f"### 时间戳: {ts}")
        L.append(f"![帧]({base_name}_frames\\{ff})")
        if t and len(t) > 3:
            L.append("```text")
            L.append(t[:300])
            L.append("```")
        else:
            L.append("*（画面未识别到清晰文字）*")
        L.append("")
    L.append("---")
    L.append("*由 video-content-extractor skill 生成*")
    
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    
    print(f"Report saved: {md_path}")
    return md_path

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python extract_video.py <video_path> [output_dir] [interval] [lang]")
        sys.exit(1)
    video = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else None
    interval = int(sys.argv[3]) if len(sys.argv) > 3 else 30
    lang = sys.argv[4] if len(sys.argv) > 4 else "chi_sim+eng"
    extract_video_content(video, out, interval, lang)
