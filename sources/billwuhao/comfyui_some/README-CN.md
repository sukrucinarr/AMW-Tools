[中文](README-CN.md) | [English](README.md) 

# ComfyUI 歌声转 midi 节点

非常快速地将 `歌声` 转换成可编辑的 midi 文件, 同时输出 midi 文件的钢琴曲音频. 
- midi 文件和音频文件保存在 `ComfyUI/output/midi` 路径下.

## 📣 更新

[2025-06-10]⚒️: 发布 v1.0.0.

## 使用

![image](https://github.com/billwuhao/ComfyUI_SOME/blob/main/images/2025-06-05_01-43-33.png)

## 安装

如果需要输出 `midi` 钢琴曲 `MP3`, 需要安装 MuseScore4, 将 MuseScore4 安装目录例如 `C:\Program Files\MuseScore 4\bin` 添加到系统 path 变量.

```
cd ComfyUI/custom_nodes
git clone https://github.com/billwuhao/ComfyUI_SOME.git
cd ComfyUI_SOME
pip install -r requirements.txt

# python_embeded
./python_embeded/python.exe -m pip install -r requirements.txt
```

## 模型下载

- [0119_continuous128_5spk.zip](https://github.com/openvpi/SOME/releases/download/v1.0.0-baseline/0119_continuous128_5spk.zip) 手动下载解压到 `ComfyUI\models\TTS` 路径下. 解压出来是文件夹 `0119_continuous256_5spk`.

- [rmvpe.pt](https://huggingface.co/lj1995/VoiceConversionWebUI/blob/main/rmvpe.pt) 与 [ComfyUI_Seed-VC](https://github.com/billwuhao/ComfyUI_Seed-VC) 共享模型, 因此放到 `ComfyUI\models\TTS\Seed-VC` 目录下.

## 鸣谢

[SOME](https://github.com/openvpi/SOME)
