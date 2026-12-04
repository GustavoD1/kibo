// afm: Apple's on-device foundation model (Apple Intelligence) as a CLI, for Kibo.
// The model is managed by macOS and runs on the Neural Engine: Kibo loads no weights into its own RAM.
// Usage: echo "texto" | afm [--instructions "..."] [--check]
import Foundation
import FoundationModels

struct PlanInput: Decodable {
    let request: String
    let skills: [String: String]
    let tools: [String: String]
}

/// Planner with a runtime JSON schema (guided generation): the output can only use the given skill and tool names.
func plan(_ raw: String, instructions: String) async throws -> String {
    let input = try JSONDecoder().decode(PlanInput.self, from: Data(raw.utf8))
    let skillNames = input.skills.keys.sorted()
    let toolNames = input.tools.keys.sorted()
    let step = DynamicGenerationSchema(name: "Step", properties: [
        .init(name: "task", description: "Sub-task in Spanish, one short imperative sentence",
              schema: DynamicGenerationSchema(type: String.self)),
        .init(name: "skill", description: "Skill that fits this sub-task",
              schema: DynamicGenerationSchema(name: "SkillName", anyOf: skillNames)),
        .init(name: "tools", description: "Only the tools this sub-task really needs (1 to 5)",
              schema: DynamicGenerationSchema(arrayOf: DynamicGenerationSchema(name: "ToolName", anyOf: toolNames),
                                              minimumElements: 1, maximumElements: 5)),
    ])
    let root = DynamicGenerationSchema(name: "Plan", properties: [
        .init(name: "weight", description: "routine: look up, short answer, take a note. complex: analyse, compare, plan, long writing",
              schema: DynamicGenerationSchema(name: "Weight", anyOf: ["routine", "complex"])),
        .init(name: "delegate", description: "true only for large code work: refactors, writing tests, multi-file programs",
              schema: DynamicGenerationSchema(type: Bool.self)),
        .init(name: "steps", description: "1 step for most requests; 2-3 only if the request has clearly separate parts",
              schema: DynamicGenerationSchema(arrayOf: DynamicGenerationSchema(referenceTo: "Step"),
                                              minimumElements: 1, maximumElements: 3)),
    ])
    let schema = try GenerationSchema(root: root, dependencies: [step])
    var prompt = "Request: \(input.request)\n\nSkills:\n"
    for name in skillNames { prompt += "- \(name): \(input.skills[name]!)\n" }
    prompt += "\nTools:\n"
    for name in toolNames { prompt += "- \(name): \(input.tools[name]!)\n" }
    let session = LanguageModelSession(instructions: instructions)
    let response = try await session.respond(to: prompt, schema: schema)
    return response.content.jsonString
}

@main
struct AFM {
    static func main() async {
        var args = Array(CommandLine.arguments.dropFirst())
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
        if args.contains("--plan") {  // structured planning (guided generation): always valid JSON
            do {
                print(try await plan(input, instructions: instructions))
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
