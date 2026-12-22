// afm: Apple's on-device foundation model (Apple Intelligence) as a CLI, for Kibo.
// The model is managed by macOS and runs on the Neural Engine: Kibo loads no weights into its own RAM.
// Usage: echo "texto" | afm [--instructions "..."] [--weight] [--check]
//        afm --listen es < audio (16 kHz, mono, signed 16-bit): dictation, one JSON line per update
import AVFoundation
import Foundation
import FoundationModels
import Speech

/// «routine» or «complex», with a runtime JSON schema (guided generation). A one-word answer without the schema got
/// 39 of 52 requests right; this gets 51 (2026-12-22).
func weight(_ request: String) async throws -> String {
    let word = DynamicGenerationSchema(name: "Weight", anyOf: ["routine", "complex"])
    let root = DynamicGenerationSchema(name: "Plan", properties: [
        .init(name: "weight", description: "routine: look up, short answer, take a note. complex: analyse, compare, plan, long writing",
              schema: word),
    ])
    let session = LanguageModelSession(
        instructions: "You are the planner of a personal assistant. Decide how much work the request takes.")
    let response = try await session.respond(to: "Request: \(request)", schema: try GenerationSchema(root: root, dependencies: []),
                                             options: GenerationOptions(sampling: .greedy))
    return try response.content.value(String.self, forProperty: "weight")
}

/// Dictation with macOS's own recognizer: text while the owner speaks, the last line right after the audio ends.
/// Exit 3: this Mac has no recognizer for the language yet (Kibo falls back to WhisperKit).
func listen(_ language: String) async throws {
    let installed = await SpeechTranscriber.installedLocales
    let own = Locale.current.region?.identifier
    let near = installed.filter { $0.language.languageCode?.identifier == language }
        .sorted { ($0.region?.identifier == own ? 0 : 1, $0.identifier) < ($1.region?.identifier == own ? 0 : 1, $1.identifier) }
    guard let locale = near.first else { exit(3) }
    if await !AssetInventory.reservedLocales.contains(where: { $0.identifier == locale.identifier }) {
        try await AssetInventory.reserve(locale: locale)  // once per app and language; without it the analyzer refuses to start
    }
    let transcriber = SpeechTranscriber(locale: locale, transcriptionOptions: [],
                                        reportingOptions: [.volatileResults, .fastResults], attributeOptions: [])
    guard let format = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16_000, channels: 1, interleaved: true)
    else { exit(3) }
    let analyzer = SpeechAnalyzer(modules: [transcriber])
    let (audio, feed) = AsyncStream<AnalyzerInput>.makeStream()
    let printing = Task {
        var done = ""
        for try await result in transcriber.results {
            let text = String(result.text.characters)
            if result.isFinal { done += text }
            emit(result.isFinal ? done : done + text)
        }
    }
    try await analyzer.start(inputSequence: audio)
    let heard = await Task.detached {
        let input = FileHandle.standardInput
        var rest = Data(), any = false
        while let data = try? input.read(upToCount: 3200), !data.isEmpty {
            rest.append(data)
            let frames = rest.count / 2
            guard frames > 0, let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(frames))
            else { continue }
            buffer.frameLength = AVAudioFrameCount(frames)
            rest.withUnsafeBytes { buffer.int16ChannelData![0].update(from: $0.bindMemory(to: Int16.self).baseAddress!, count: frames) }
            rest = Data(rest.dropFirst(frames * 2))
            feed.yield(AnalyzerInput(buffer: buffer))
            any = true
        }
        feed.finish()
        return any
    }.value
    guard heard else { return print("{\"end\": true}") }  // with no audio at all the analyzer never finishes
    try await analyzer.finalizeAndFinishThroughEndOfInput()
    try await printing.value
    print("{\"end\": true}")
}

func emit(_ text: String) {
    guard let line = try? JSONEncoder().encode(["text": text]) else { return }
    FileHandle.standardOutput.write(line + Data("\n".utf8))
}

@main
struct AFM {
    static func main() async {
        var args = Array(CommandLine.arguments.dropFirst())
        if args.first == "--listen" {
            do {
                try await listen(args.count > 1 ? args[1] : "es")
            } catch {
                FileHandle.standardError.write("afm: \(error)\n".data(using: .utf8)!)
                exit(1)
            }
            return
        }
        let model = SystemLanguageModel.default
        if args.first == "--check" {
            switch model.availability {
            case .available: print("available")
            case .unavailable(let reason): print("unavailable: \(reason)")
            }
            return
        }
        var instructions = "Responde en español, de forma breve y fiel a los datos dados. No inventes."
        if let i = args.firstIndex(of: "--instructions"), i + 1 < args.count {
            instructions = args[i + 1]
            args.removeSubrange(i...i + 1)
        }
        guard case .available = model.availability else {
            FileHandle.standardError.write("afm: model unavailable\n".data(using: .utf8)!)
            exit(2)
        }
        let input = String(data: FileHandle.standardInput.readDataToEndOfFile(), encoding: .utf8) ?? ""
        if args.contains("--weight") {
            do {
                print(try await weight(input))
            } catch {
                FileHandle.standardError.write("afm: \(error)\n".data(using: .utf8)!)
                exit(1)
            }
            return
        }
        do {
            let session = LanguageModelSession(instructions: instructions)
            let response = try await session.respond(to: input)
            print(response.content)
        } catch {
            FileHandle.standardError.write("afm: \(error)\n".data(using: .utf8)!)
            exit(1)
        }
    }
}
