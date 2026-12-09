# Echo — Local AI Voice Assistant

**A personal, conversational AI assistant that runs on your computer.**

Echo brings natural voice conversations to your desktop using local speech recognition, a configurable language model, and neural text-to-speech. Say **“Hey Echo”** to start a conversation, ask a question, explore an idea, or simply chat.

This is the **Conversational Edition** of Echo, an early-stage project built with Python. It focuses on voice interaction rather than computer automation.

### First-time startup

On the first launch, Echo automatically downloads the required speech recognition and neural voice models.

The neural voice model alone requires approximately 3 GB of downloaded model files. An active internet connection and sufficient disk space are required during initial setup.

The desktop interface may temporarily return to standby while the models are downloading. Once initialization is complete, subsequent launches should be faster.

Improved download progress indicators and initialization status messages are planned for future releases.

## Features

- Custom **Hey Echo** wake-word detection with openWakeWord.
- Local speech-to-text using faster-whisper.
- Voice activity detection with Silero VAD.
- Natural voice responses using Chatterbox Nano.
- Configurable local language models through Ollama; Gemma 3 1B is the recommended starting model.
- Follow-up conversations without repeating the wake word for every message.
- Desktop widget, system tray controls, and a conversation interface built with PySide6.
- Pause and resume controls.
- Local inference without requiring a paid cloud AI API. Initial installation and model downloads require internet access.

## Architecture

```mermaid
flowchart LR
    A[Microphone] --> B[openWakeWord]
    B --> C[Silero VAD]
    C --> D[faster-whisper]
    D --> E[Ollama / Gemma]
    E --> F[Chatterbox Nano]
    F --> G[Speaker / Headphones]
    E --> H[Desktop conversation UI]
```

| Component | Technology |
| --- | --- |
| Application | Python 3.10 |
| Wake-word detection | openWakeWord / ONNX |
| Voice activity detection | Silero VAD |
| Speech recognition | faster-whisper |
| Language model | Ollama / Gemma 3 1B (configurable) |
| Text-to-speech | Chatterbox Nano |
| Desktop interface | PySide6 |

## Getting started

### Prerequisites

- Windows 10 or 11 (Windows 11 is the development environment; other platforms are not yet verified).
- Python 3.10, 64-bit.
- [Ollama](https://ollama.com/download) installed locally.
- A working microphone and speakers or headphones.
- Sufficient disk space for speech and language models.
- 16 GB RAM is a practical development reference, not a verified minimum requirement. Performance depends on the models and hardware selected.

All commands below are intended for Windows Command Prompt (CMD), from the project root.

### 1. Clone the repository

Clone this repository using the URL shown by GitHub's **Code** button, then open CMD in the cloned directory.

### 2. Download a language model

Start Ollama and run:

```cmd
ollama pull gemma3:1b
```

Verify that the model is available:

```cmd
ollama list
```

Ollama should be running at `http://localhost:11434` when Echo starts.

### 3. Create the Python environments

Echo uses separate environments for its main application and neural voice worker, to keep their dependencies isolated.

```cmd
py -3.10 -m venv venv
py -3.10 -m venv venv_chatterbox
```

Install the dependencies from the release's environment-specific requirements files:

```cmd
venv\Scripts\python.exe -m pip install -r requirements.txt
venv_chatterbox\Scripts\python.exe -m pip install -r requirements-chatterbox.txt
```

**Early release note:** These requirements files must be supplied by the maintainer using the working environments. Exact dependency versions are important, particularly for Chatterbox Nano. If either file is missing, the installation instructions are not yet complete.

### 4. Prepare model assets

Echo expects its custom wake-word model at:

```text
models/hey_echo_single.onnx
```

Obtain this model from the repository or an authorized release asset before starting Echo. Other pretrained model weights should be downloaded by their respective libraries or installed according to their upstream documentation. The first run may take longer while required assets are downloaded and initialized.

Keep the supplied application assets, including any approved voice clips and UI resources, in their original directories. If the included introduction-generation script is present and the cached introduction is missing, generate it after setting up Chatterbox:

```cmd
venv_chatterbox\Scripts\python.exe generate_introduction.py
```

### 5. Launch Echo

```cmd
start_echo.cmd
```

Alternatively, if the launcher is unavailable, start the desktop entry point with the main environment:

```cmd
venv\Scripts\python.exe echo_desktop.py
```

Wait for Echo to initialize, then say **“Hey Echo”** and begin speaking. Use the desktop widget or tray controls to pause or resume listening.

## Change the language model

Open `assistant.py` and locate the Ollama configuration:

```python
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "gemma3:1b"
```

Change `MODEL_NAME` to the exact name of a compatible chat model listed by `ollama list`, then restart Echo. You can also customize `SYSTEM_PROMPT` in the same file to change Echo's personality and conversational style.

Larger models may improve response quality but increase memory usage and response time.

## Example conversations

**You:** Hey Echo, explain how a computer processor works.

**Echo:** A processor is the part of your computer that executes instructions and performs calculations. Think of it as the engine that keeps everything running.

**You:** Can you open Notepad for me?

**Echo:** I can't open applications in this version yet. Computer automation is planned for future updates.

These are illustrative conversations, not guaranteed model outputs.

## Current limitations

Echo is a conversational assistant. This edition does **not** execute shell commands, open applications on request, modify user files, browse the web, send emails, or run external tasks. It can explain how to perform such tasks manually.

The language model can produce inaccurate answers. Recognition and speech quality depend on the microphone, background noise, selected models, and available computing resources. A local model cannot provide live information without a separate data source.

## Privacy

Echo is designed to use local inference through the local Ollama server and local speech models. No cloud AI API is required for ordinary conversation after setup. Model installation and dependency downloads may contact external services.

The application listens for its wake word while enabled. Use its pause controls or exit the application when you do not want microphone input processed. Keep any local recordings, conversation data, logs, credentials, and model caches private; do not commit them to a public repository. A remote Ollama endpoint or modified dependency configuration can change this privacy behavior.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| Ollama connection fails | Ensure Ollama is running and the configured endpoint is correct. |
| Model not found | Run `ollama list`, pull the desired model, and check `MODEL_NAME`. |
| Wake word is not detected | Check the Windows default microphone, input volume, model file and detection settings. |
| No voice output | Check the default audio output, Chatterbox environment and model initialization. |
| Slow responses | Use a smaller language model, close memory-intensive applications, and allow first-run model loading to finish. |

## Roadmap

Future research may include better speech interaction, configurable settings, personal memory, task planning, and carefully validated computer automation. These are potential improvements, not a commitment to a particular release date.

## Contributing

Feedback, bug reports and suggestions are welcome. When reporting an issue, include your operating system, Python version, selected Ollama model, hardware and the steps to reproduce the problem. Remove private conversation content, credentials and personal information from any logs before sharing.

## Acknowledgements

Echo builds on the work of the following projects:

- [Ollama](https://github.com/ollama/ollama)
- [Gemma](https://ai.google.dev/gemma)
- [openWakeWord](https://github.com/dscripka/openWakeWord)
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- [Silero VAD](https://github.com/snakers4/silero-vad)
- [Chatterbox](https://github.com/resemble-ai/chatterbox)
- [Qt for Python / PySide6](https://doc.qt.io/qtforpython-6/)

## License

The maintainer must specify the project license before distributing Echo as open-source software. Third-party dependencies, model weights, and audio assets remain subject to their respective licenses and redistribution terms.
