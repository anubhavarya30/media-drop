# Generators for @thetop1percent.ai (rebuilt Dec 18 2026 after a workspace reset wiped /home/claude/reelgen)

Setup in a fresh workspace:
    pip install kokoro-onnx soundfile opencv-python pillow numpy --break-system-packages
    mkdir -p ~/.cache/kokoro && cd ~/.cache/kokoro
    curl -fL -o kokoro-v1.0.onnx https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
    curl -fL -o voices-v1.0.bin  https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
    ln -sfn /home/claude/media-drop/generators /home/claude/reelgen   # old paths keep working

Carousel: python3 make_post.py spec.json outdir   (editorial type; see spec examples in specs/)
Reel:     python3 make_reel.py spec.json out.mp4  (themes: night, editorial; voice from VOICE.txt = af_heart, speed 1.0)
Fonts (OFL, Google Fonts): Archivo Black, Instrument Serif Italic, DM Serif Display, Space Grotesk.
