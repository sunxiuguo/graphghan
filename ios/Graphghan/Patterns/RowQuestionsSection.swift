import GraphghanCore
import SwiftUI

/// The written rows that differ from the picture, one card each, for the maker to settle or leave
/// (verification spec §6.3). The chart is as drawn until a row is taken as written, and nothing here
/// has to be answered before "Add to library".
struct RowQuestionsSection: View {
    let state: PDFImportState
    let chart: Int
    let palette: [ChartDraft.Palette]

    /// More than this is a bad reading and not a set of choices.
    static let most = 12

    private var rows: [RowQuestion] { state.questions[chart]?.rows ?? [] }

    var body: some View {
        if !rows.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                if rows.count > Self.most {
                    Text(Self.tooMany(rows.count)).font(Font.Heather.caption).foregroundStyle(Color.ink2)
                    if rows.contains(where: { state.answers[chart]?[$0.row] == nil }) {
                        Button("Keep all as drawn") { keepAll() }.font(Font.Heather.caption)
                    }
                } else {
                    Text(Self.intro(rows.count)).font(Font.Heather.caption).foregroundStyle(Color.ink2)
                    ForEach(rows) { q in
                        RowQuestionCard(question: q, palette: palette, answer: state.answers[chart]?[q.row]) { answer in
                            state.answers[chart, default: [:]][q.row] = answer
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    func keepAll() {
        state.answers[chart] = Dictionary(uniqueKeysWithValues: rows.map { ($0.row, .drawn) })
    }

    nonisolated static func intro(_ rows: Int) -> String {
        (rows == 1 ? "One row differs from its written instructions." : "\(rows) rows differ from their written instructions.")
            + " Look at the PDF and pick the right one, or leave it as drawn."
    }

    nonisolated static func tooMany(_ rows: Int) -> String {
        "\(rows) rows differ from their written instructions, too many to settle here. The chart is as drawn; compare it with the PDF before you start."
    }
}

struct RowQuestionCard: View {
    let question: RowQuestion
    let palette: [ChartDraft.Palette]
    let answer: RowAnswer?
    /// Nil takes the answer back.
    let choose: (RowAnswer?) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Row \(question.row)").font(Font.Heather.body).foregroundStyle(Color.ink)
            choice("As drawn", question.drawn, .drawn, enabled: true)
            if !question.written.isEmpty {
                choice("As written", question.written, .written, enabled: question.asWritten != nil)
            }
            if let why = question.why {
                Text(why).font(Font.Heather.caption).foregroundStyle(Color.ink2)
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.ground.opacity(0.5))
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    private func choice(_ title: String, _ runs: [RowQuestion.Run], _ value: RowAnswer, enabled: Bool) -> some View {
        Button { choose(answer == value ? nil : value) } label: {
            HStack(alignment: .top, spacing: 10) {
                Image(systemName: answer == value ? "checkmark.circle.fill" : "circle")
                    .foregroundStyle(enabled ? Color.ink : Color.ink2)
                    .opacity(enabled ? 1 : 0.3)
                VStack(alignment: .leading, spacing: 4) {
                    Text(title).font(Font.Heather.caption).foregroundStyle(Color.ink2)
                    if !runs.isEmpty { strip(runs) }
                    Text(Self.words(runs, palette)).font(Font.Heather.caption).foregroundStyle(Color.ink).multilineTextAlignment(.leading)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(!enabled)
        .accessibilityLabel("Row \(question.row), \(title.lowercased()): \(Self.words(runs, palette))")
        .accessibilityAddTraits(answer == value ? .isSelected : [])
    }

    /// The row in the order it is worked, each colour as long as its stitches.
    private func strip(_ runs: [RowQuestion.Run]) -> some View {
        let total = max(1, runs.reduce(0) { $0 + $1.count })
        return GeometryReader { space in
            HStack(spacing: 0) {
                ForEach(Array(runs.enumerated()), id: \.offset) { _, run in
                    Rectangle().fill(colour(run)).frame(width: space.size.width * CGFloat(run.count) / CGFloat(total))
                }
            }
        }
        .frame(height: 14)
        .overlay(RoundedRectangle(cornerRadius: 3).stroke(Color.ink2.opacity(0.4)))
        .clipShape(RoundedRectangle(cornerRadius: 3))
        .accessibilityHidden(true)
    }

    private func colour(_ run: RowQuestion.Run) -> Color {
        guard let g = run.colour, palette.indices.contains(g) else { return .clear }
        return HexColor.color(palette[g].hex)
    }

    /// "2 cream, 5 green": the chart's names for its colours, or the printed code when it has none.
    nonisolated static func words(_ runs: [RowQuestion.Run], _ palette: [ChartDraft.Palette]) -> String {
        // A written row past the last one drawn, or a shaped row with nothing on it.
        guard !runs.isEmpty else { return "no stitches" }
        return runs.map { run in
            guard let g = run.colour, palette.indices.contains(g) else { return "\(run.count) \(run.code)" }
            // Two colours can have one name, which then says nothing without the code.
            let shared = palette.filter { $0.name == palette[g].name }.count > 1
            return "\(run.count) \(palette[g].name.lowercased())" + (shared ? " (\(palette[g].code))" : "")
        }.joined(separator: ", ")
    }
}
