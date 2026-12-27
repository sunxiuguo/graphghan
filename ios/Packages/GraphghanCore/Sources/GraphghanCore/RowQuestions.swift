import Foundation

/// Which reading of a row the maker settled on.
public enum RowAnswer: Sendable, Equatable { case drawn, written }

/// One written row that differs from the picture, as the import sheet puts it to the maker
/// (verification spec §6.3).
public struct RowQuestion: Sendable, Equatable, Identifiable {
    /// A stretch of one colour in working order. `colour` is the chart's palette index, nil for a
    /// written code the chart has no colour for; then `code` is all there is to show.
    public struct Run: Sendable, Equatable {
        public let colour: Int?
        public let code: String
        public let count: Int
        public init(colour: Int?, code: String, count: Int) {
            self.colour = colour
            self.code = code
            self.count = count
        }
    }
    public let row: Int
    /// Which of the chart's rows it is, from the top.
    public let line: Int
    public let drawn: [Run]
    public let written: [Run]
    /// The chart's row if the written one is taken, as the format's run string; nil when it cannot be.
    public let asWritten: String?
    /// What is wrong, for a row that cannot be taken as written.
    public let why: String?
    public var id: Int { row }
    public init(row: Int, line: Int, drawn: [Run], written: [Run], asWritten: String?, why: String?) {
        self.row = row
        self.line = line
        self.drawn = drawn
        self.written = written
        self.asWritten = asWritten
        self.why = why
    }
}

/// Everything there is to ask about one chart, from its check.
public struct ChartQuestions: Sendable, Equatable {
    public let rows: [RowQuestion]
    /// About the chart as a whole. The picture stands, and there is nothing to pick.
    public let whole: [String]
    public var isEmpty: Bool { rows.isEmpty && whole.isEmpty }

    public init(rows: [RowQuestion] = [], whole: [String] = []) {
        self.rows = rows
        self.whole = whole
    }

    /// `grid` is the picture, in `palette` indexes; `written` the rows it was compared with.
    public init(_ found: Comparison, grid: [UInt8], width: Int, height: Int, palette: [ChartDraft.Palette],
                written: [RowsChart.Row], codes: [String], row1: String = "bottom-right") {
        whole = found.whole.map(\.message)
        let layout = Layout(corner: row1, turns: true)
        // The chart's colour for a written code; two of them for one code settle nothing.
        var colours: [String: Int] = [:]
        for (g, k) in found.pairing where codes.indices.contains(k) && palette.indices.contains(g) {
            colours[codes[k]] = colours[codes[k]] == nil ? g : -1
        }
        colours = colours.filter { $0.value >= 0 }
        var asked: [RowQuestion] = []
        for finding in found.findings {
            guard let row = finding.row, !asked.contains(where: { $0.row == row }) else { continue }
            let y = layout.y(row, height: height)
            guard (0..<height).contains(y) else {
                asked.append(RowQuestion(row: row, line: y, drawn: [], written: [], asWritten: nil, why: finding.message))
                continue
            }
            let cellsDrawn = Array(grid[(y * width)..<((y + 1) * width)])
            let columns = (0..<width).filter { cellsDrawn[$0] != found.ground }
            let leftward = layout.readsRightToLeft(row)
            let drawn = Self.runs((leftward ? Array(columns.reversed()) : columns).map { Int(cellsDrawn[$0]) })
                .map { RowQuestion.Run(colour: $0.colour, code: palette.indices.contains($0.colour) ? palette[$0.colour].code : "?", count: $0.count) }
            let same = written.filter { $0.row == row }
            guard same.count == 1, let w = same.first else {
                asked.append(RowQuestion(row: row, line: y, drawn: drawn, written: [], asWritten: nil, why: finding.message))
                continue
            }
            let runs = w.runs.map { RowQuestion.Run(colour: colours[$0.code], code: $0.code, count: $0.count) }
            var why: String?
            if finding.code != "src.row" {
                why = finding.message
            } else if w.stitches != columns.count {
                why = "It is written as \(PictureChart.stitches(w.stitches)), and the chart has \(columns.count) there."
            } else if let unknown = runs.first(where: { $0.colour == nil }) {
                let k = codes.firstIndex(of: unknown.code)
                let several = found.pairing.values.filter { $0 == k }.count > 1
                why = several ? "The chart has more than one colour where it says \(unknown.code)."
                    : "It uses \(unknown.code), which isn't one of this chart's colours."
            }
            var asWritten: String?
            if why == nil {
                var cells = runs.flatMap { [Int](repeating: $0.colour ?? 0, count: $0.count) }
                if leftward { cells.reverse() }
                var new = cellsDrawn.map(Int.init)
                for (x, c) in zip(columns, cells) { new[x] = c }
                // A chart with a background colour does not open when a row has that colour between two
                // stitches, or nothing else.
                let empty = palette.firstIndex { $0.use == ChartDraft.Palette.noStitch }
                let worked = new.indices.filter { new[$0] != empty }
                if let empty, worked.isEmpty || worked[worked.count - 1] - worked[0] + 1 != worked.count {
                    why = "It puts \(palette[empty].name.lowercased()) among the stitches, and the chart keeps that colour for its background."
                } else {
                    asWritten = ChartWriter.runString(Self.runs(new).map { (code: palette[$0.colour].code, count: $0.count) })
                }
            }
            asked.append(RowQuestion(row: row, line: y, drawn: drawn, written: runs, asWritten: asWritten, why: why))
        }
        rows = asked
    }

    private static func runs(_ cells: [Int]) -> [(colour: Int, count: Int)] {
        var out: [(colour: Int, count: Int)] = []
        for c in cells {
            if let last = out.last, last.colour == c { out[out.count - 1].count += 1 } else { out.append((c, 1)) }
        }
        return out
    }

    /// The draft and its record as the maker left the questions: a row taken as written goes into the
    /// chart, and either answer settles it. No answers leaves both as they were.
    public func apply(_ answers: [Int: RowAnswer], to draft: ChartDraft, record: ImportRecord) -> (draft: ChartDraft, record: ImportRecord) {
        var draft = draft
        var record = record
        var settled = Set(record.rowsAnswered)
        for q in rows {
            guard let answer = answers[q.row] else { continue }
            if answer == .written {
                guard let new = q.asWritten, draft.rows.indices.contains(q.line) else { continue }
                draft.rows[q.line] = new
            }
            settled.insert(q.row)
        }
        record.rowsAnswered = settled.sorted()
        return (draft, record)
    }
}
