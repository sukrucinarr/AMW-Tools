// hopbot-speech: on-device dictation for HopBot's message box. It records the
// microphone and transcribes it with Apple's speech recognizer, preferring
// on-device recognition so audio never leaves the Mac. It reads one JSON command
// per line on stdin ({"cmd":"start","locale":"en-US"}, {"cmd":"stop"},
// {"cmd":"cancel"}) and writes one JSON event per line on stdout:
//   {"type":"state","value":"listening"|"stopped"}
//   {"type":"partial","text":"…"}   the whole transcript so far, revised as it goes
//   {"type":"final","text":"…"}     after stop
//   {"type":"level","value":0-1}    input loudness, for the waveform
//   {"type":"error","code":"denied"|"mic_denied"|"unavailable"|"failed","message":"…"}
//
// macOS asks permission on behalf of the app responsible for a process. HopBot's
// renderer host doesn't declare speech recognition, so this helper re-launches
// itself as its own responsible process (with the usage strings embedded in its
// Info.plist section) before touching the microphone or the recognizer.

import AVFoundation
import Darwin
import Foundation
import Speech

func emit(_ object: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: object), let line = String(data: data, encoding: .utf8) else { return }
    FileHandle.standardOutput.write((line + "\n").data(using: .utf8)!)
}

// MARK: - becoming our own responsible process

typealias DisclaimFn = @convention(c) (UnsafeMutablePointer<posix_spawnattr_t?>, Int32) -> Int32

/// Re-launches this helper so macOS treats it as its own app; returns only if that isn't possible (or already done).
func relaunchDisclaimed() {
    if ProcessInfo.processInfo.environment["HOPBOT_SPEECH_CHILD"] == "1" { return }
    guard let symbol = dlsym(UnsafeMutableRawPointer(bitPattern: -2), "responsibility_spawnattrs_setdisclaim") else { return }
    let disclaim = unsafeBitCast(symbol, to: DisclaimFn.self)
    var attrs: posix_spawnattr_t?
    posix_spawnattr_init(&attrs)
    defer { posix_spawnattr_destroy(&attrs) }
    guard disclaim(&attrs, 1) == 0 else { return }
    let path = CommandLine.arguments[0]
    var env = ProcessInfo.processInfo.environment
    env["HOPBOT_SPEECH_CHILD"] = "1"
    let argv: [UnsafeMutablePointer<CChar>?] = CommandLine.arguments.map { strdup($0) } + [nil]
    let envp: [UnsafeMutablePointer<CChar>?] = env.map { strdup("\($0.key)=\($0.value)") } + [nil]
    var pid: pid_t = 0
    guard posix_spawn(&pid, path, nil, &attrs, argv, envp) == 0 else { return }
    // Pass on termination so the child never outlives HopBot.
    for sig in [SIGTERM, SIGINT, SIGHUP] {
        signal(sig, SIG_IGN)
        let source = DispatchSource.makeSignalSource(signal: sig, queue: .main)
        source.setEventHandler { kill(pid, sig) }
        source.resume()
        signalSources.append(source)
    }
    DispatchQueue.global().async {
        var status: Int32 = 0
        waitpid(pid, &status, 0)
        exit((status >> 8) & 0xff)
    }
    dispatchMain()
}

var signalSources: [DispatchSourceSignal] = []

// MARK: - dictation

final class Dictation {
    private let engine = AVAudioEngine()
    private var recognizer: SFSpeechRecognizer?
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var lastText = ""
    private var lastLevelAt = Date.distantPast
    private var stopping = false
    private var cancelled = false

    func start(locale: String?) {
        guard task == nil else { return }
        requestPermissions { ok in
            guard ok else { return }
            self.begin(locale: locale)
        }
    }

    private func requestPermissions(_ done: @escaping (Bool) -> Void) {
        SFSpeechRecognizer.requestAuthorization { status in
            DispatchQueue.main.async {
                guard status == .authorized else {
                    emit(["type": "error", "code": "denied", "message": "Speech recognition is turned off for HopBot Dictation."])
                    return done(false)
                }
                AVCaptureDevice.requestAccess(for: .audio) { granted in
                    DispatchQueue.main.async {
                        if !granted { emit(["type": "error", "code": "mic_denied", "message": "Microphone access is turned off for HopBot Dictation."]) }
                        done(granted)
                    }
                }
            }
        }
    }

    private func begin(locale: String?) {
        let recognizer = locale.flatMap { SFSpeechRecognizer(locale: Locale(identifier: $0)) } ?? SFSpeechRecognizer()
        guard let recognizer, recognizer.isAvailable else {
            emit(["type": "error", "code": "unavailable", "message": "Speech recognition isn't available for this language right now."])
            return
        }
        self.recognizer = recognizer
        let request = SFSpeechAudioBufferRecognitionRequest()
        request.shouldReportPartialResults = true
        if #available(macOS 13, *) { request.addsPunctuation = true }
        if recognizer.supportsOnDeviceRecognition { request.requiresOnDeviceRecognition = true }
        self.request = request
        lastText = ""
        stopping = false
        cancelled = false

        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, _ in
            self?.request?.append(buffer)
            self?.reportLevel(buffer)
        }
        do {
            engine.prepare()
            try engine.start()
        } catch {
            input.removeTap(onBus: 0)
            emit(["type": "error", "code": "failed", "message": "Couldn't start the microphone: \(error.localizedDescription)"])
            return
        }
        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            DispatchQueue.main.async { self?.handle(result: result, error: error) }
        }
        emit(["type": "state", "value": "listening", "onDevice": request.requiresOnDeviceRecognition])
    }

    private func reportLevel(_ buffer: AVAudioPCMBuffer) {
        let now = Date()
        guard now.timeIntervalSince(lastLevelAt) > 0.05, let channel = buffer.floatChannelData?[0] else { return }
        lastLevelAt = now
        var sum: Float = 0
        let count = Int(buffer.frameLength)
        for i in 0..<count { sum += channel[i] * channel[i] }
        let rms = count > 0 ? sqrt(sum / Float(count)) : 0
        let level = min(1, max(0, (20 * log10(max(rms, 1e-6)) + 50) / 50)) // -50 dB … 0 dB
        emit(["type": "level", "value": (level * 100).rounded() / 100])
    }

    private func handle(result: SFSpeechRecognitionResult?, error: Error?) {
        if cancelled { return }
        if let result {
            lastText = result.bestTranscription.formattedString
            if result.isFinal {
                finish(text: lastText)
                return
            }
            emit(["type": "partial", "text": lastText])
        }
        if let error {
            // Stopping ends the audio; a "no speech" error then just means an empty transcript.
            if stopping { finish(text: lastText) } else {
                emit(["type": "error", "code": "failed", "message": error.localizedDescription])
                teardown()
            }
        }
    }

    func stop() {
        guard task != nil, !stopping else { return }
        stopping = true
        stopAudio()
        request?.endAudio()
        // If the recognizer never sends a final result, finish with what we have.
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) { [weak self] in
            guard let self, self.task != nil, self.stopping else { return }
            self.finish(text: self.lastText)
        }
    }

    func cancel() {
        guard task != nil else { return }
        cancelled = true
        task?.cancel()
        teardown()
    }

    private func finish(text: String) {
        guard task != nil else { return }
        emit(["type": "final", "text": text])
        teardown()
    }

    private func stopAudio() {
        if engine.isRunning { engine.stop() }
        engine.inputNode.removeTap(onBus: 0)
    }

    private func teardown() {
        stopAudio()
        task = nil
        request = nil
        stopping = false
        emit(["type": "state", "value": "stopped"])
    }
}

// MARK: - main

relaunchDisclaimed()

let dictation = Dictation()
setvbuf(stdout, nil, _IOLBF, 0)

DispatchQueue.global().async {
    while let line = readLine() {
        guard let data = line.data(using: .utf8),
              let command = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let cmd = command["cmd"] as? String else { continue }
        DispatchQueue.main.async {
            switch cmd {
            case "start": dictation.start(locale: command["locale"] as? String)
            case "stop": dictation.stop()
            case "cancel": dictation.cancel()
            default: emit(["type": "error", "code": "failed", "message": "unknown command \(cmd)"])
            }
        }
    }
    // HopBot closed our stdin: it quit or no longer needs us.
    DispatchQueue.main.async { dictation.cancel(); exit(0) }
}

dispatchMain()
