"""Every asset of the game, extracted to assets/ or checked against the game's files.

    py -3 tools/assets/extract.py            runs every extractor
    py -3 tools/assets/extract.py --check    runs every extractor's check: what is built from assets/
                                             against the game's bytes

The game's folder is game/ (ROBOTECH_GAME names another); the assets go to assets/ (ROBOTECH_ASSETS).
An extractor a kind: textures (PNG), meshes (glTF), models (nodes, motions and terrain as text and PNG),
scene (materials, lights, particles and the small classes as text), sounds (voices, music and effects
as WAV), levels and ai (text), strings (the game's texts).
"""
import os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
EXTRACTORS = ["strings", "textures", "meshes", "models", "scene", "sounds", "levels", "ai"]


def main():
    failed = []
    for name in EXTRACTORS:
        start = time.time()
        print("=== %s" % name, flush=True)
        code = subprocess.call([sys.executable, os.path.join(HERE, name + ".py")] + sys.argv[1:])
        print("    %s, %d s" % ("done" if code == 0 else "FAILED (%d)" % code, time.time() - start), flush=True)
        if code:
            failed.append(name)
    if failed:
        sys.exit("failed: %s" % ", ".join(failed))


if __name__ == "__main__":
    main()
