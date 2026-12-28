import Foundation

/// Two parts of a pattern that say different things (docs/chart-format.md §Verification). Every one
/// is an `ask`: proved, but nothing in the file says which part is the mistake, so the pattern still
/// opens. What refuses is thrown where it is read (`ChartError`, `SequenceError`, `BundleError`,
/// `RowsError`).
public struct Finding: Equatable, Sendable {
    /// The code both readers give this problem.
    public let code: String
    /// For the maker, as a whole sentence.
    public let message: String
    /// The row a question is about, by its number; nil for one about the whole chart.
    public let row: Int?
    /// Where the rows fit better: the corner row 1 starts in, and which way every row reads.
    public let corner: String?
    public let everyRow: String?
    public init(code: String, message: String, row: Int? = nil, corner: String? = nil, everyRow: String? = nil) {
        self.code = code
        self.message = message
        self.row = row
        self.corner = corner
        self.everyRow = everyRow
    }
}

/// Where a pattern contradicts itself. Mirrors graphghan.agreement: the same comparisons in the same
/// order, held together by `fixtures/verify/expected.json`.
public enum Agreement {
    // MARK: reading a line of row text

    private static let row = "(?:rows?|rounds?|rnds?|r)"
    /// "Row 3 (RS):", "R 57 [←]:", "R 2 - R 26:". The colon is what makes it a label and not a word of
    /// the instruction, and a list ("Rows 5, 7 and 9:") is left alone.
    private static let labelRe = expression(
        "^\\s*\(row)\\.?\\s*([0-9]{1,9})(?:\\s*(?:-|–|—|to)\\s*(?:\(row)\\.?\\s*)?([0-9]{1,9}))?\\s*(?:[(\\[][^)\\]]*[)\\]]\\s*)*:")
    private static let passLabelRe = expression("^\\s*\(row)\\.?\\s*([0-9]{1,9})")
    private static let cellWords: Set<String> = ["box", "boxes", "square", "squares", "block", "blocks", "tile", "tiles"]
    /// A total closes the text: "(189 sts)", "[25]", "(14 boxes).". "(sc, inc) x (3)" is how often, not
    /// how many.
    private static let totalRe = expression(
        "(?<![\\s)][x×]\\s)(?<![\\s)][x×])[(\\[]\\s*([0-9]{1,9})\\s*(stitches|stitch|sts|st|squares|square|blocks|block|boxes|tiles|box|tile)?\\s*[)\\]]\\s*\\.?\\s*$")
    /// Readers round a half differently (1.25 is 1.3 here and 1.2 in Python).
    private static let rounding = 0.15

    private static func expression(_ pattern: String) -> NSRegularExpression {
        try! NSRegularExpression(pattern: pattern, options: [.caseInsensitive])
    }

    /// The match's groups, the whole match first; nil for a group that took no part.
    private static func groups(_ re: NSRegularExpression, in text: String) -> [String?]? {
        guard let match = re.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) else { return nil }
        return (0 ..< match.numberOfRanges).map { i in Range(match.range(at: i), in: text).map { String(text[$0]) } }
    }

    /// The row, or the range of rows, a line of row text says it is.
    static func rowNumber(_ text: String) -> (first: Int, last: Int)? {
        guard let g = groups(labelRe, in: text), let first = g[1].flatMap({ Int($0) }) else { return nil }
        return (first, g[2].flatMap { Int($0) } ?? first)
    }

    /// The total a line of row text ends with, and the word it counts in ("" for a bare number).
    static func printedTotal(_ text: String) -> (count: Int, word: String)? {
        // Looked for near the end only: a line of ten thousand spaces is not a total.
        let end = String(text.trimmingCharacters(in: .whitespacesAndNewlines).suffix(60))
        guard let g = groups(totalRe, in: end), let count = g[1].flatMap({ Int($0) }) else { return nil }
        return (count, (g[2] ?? "").lowercased())
    }

    private static func isBlank(_ text: String) -> Bool {
        text.allSatisfy(\.isWhitespace)
    }

    /// The label as printed, without its colon.
    private static func label(of text: String) -> String {
        ((groups(labelRe, in: text)?.first ?? nil) ?? "").trimmingCharacters(in: CharacterSet(charactersIn: ":").union(.whitespacesAndNewlines))
    }

    /// A labelled row: where it is listed, what its label says, and the least and the most the pattern's
    /// own numbering can be ahead of the listed place for the label to be right.
    private struct Numbered {
        let index: Int
        let label: (first: Int, last: Int)
        let low: Int
        let high: Int
        func allows(_ offset: Int) -> Bool { low <= offset && offset <= high }
    }

    /// The rows whose printed number is off. A pattern may number its rows from anywhere, so the offset
    /// the most rows allow is its own numbering; where several do as well, the rows are taken to count
    /// from where they stand. A section that starts again at 1 has a numbering of its own.
    private static func misnumbered(_ rows: [Numbered]) -> [Int] {
        var sections: [[Numbered]] = [[]]
        for (i, row) in rows.enumerated() {
            if i > 0, row.label.first == 1, row.label != rows[i - 1].label, startsAgain(rows, at: i) { sections.append([]) }
            sections[sections.count - 1].append(row)
        }
        return sections.flatMap { section -> [Int] in
            let tally = votes(section)
            let most = tally.map(\.count).max() ?? 0
            let best = tally.filter { $0.count == most }
            let usual = best.count == 1 ? best[0].offset : 0
            return section.filter { !$0.allows(usual) }.map(\.index)
        }
    }

    /// How many rows allow each offset: those that begin at or before it, less those that end before
    /// it. Counted in one walk over sorted lists, because a file may hold 100,000 rows.
    private static func votes(_ section: [Numbered]) -> [(offset: Int, count: Int)] {
        let placed = section.filter { $0.low <= $0.high }
        let lows = placed.map(\.low).sorted(), highs = placed.map(\.high).sorted()
        var begun = 0, ended = 0
        return Set(section.map(\.low) + [0]).sorted().map { offset in
            while begun < lows.count, lows[begun] <= offset { begun += 1 }
            while ended < highs.count, highs[ended] < offset { ended += 1 }
            return (offset: offset, count: begun - ended)
        }
    }

    /// Whether the rows count up from this 1. When it is the last, whether they counted up to it: rows
    /// listed backwards end at 1 too.
    private static func startsAgain(_ rows: [Numbered], at i: Int) -> Bool {
        if i + 1 < rows.count { return rows[i + 1].allows(rows[i].low) }
        return i >= 2 && rows[i - 1].allows(rows[i - 2].low)
    }

    // MARK: a chart

    /// What a chart says twice and differently: its written rows against its passes, and its stated
    /// numbers against its grid.
    public static func findings(chart: Chart) -> [Finding] {
        writtenFindings(chart) + statsFindings(chart)
    }

    private static func writtenFindings(_ chart: Chart) -> [Finding] {
        guard let written = chart.written, !written.isEmpty else { return [] }
        let passes = (try? WorkSequence(chart: chart))?.passes
        let slack = chart.document.gauge.boundary?.countsAsStitch == true ? 1 : 0
        func name(_ i: Int) -> String {
            guard let label = passes?[i].label, !label.isEmpty else { return "Row \(i + 1)" }
            return label
        }
        var blank: [Finding] = [], miscounted: [Finding] = [], numbered: [Numbered] = []
        for (i, text) in written.enumerated() {
            guard !isBlank(text) else {
                blank.append(Finding(code: "self.text", message: "\(name(i)) has no instructions written for it."))
                continue
            }
            guard let pass = passes?[i] else { continue }
            if let printed = rowNumber(text), let own = groups(passLabelRe, in: pass.label)?[1].flatMap({ Int($0) }) {
                numbered.append(Numbered(index: i, label: printed, low: printed.first - own, high: printed.last - own))
            }
            // Stitch words and bare numbers count stitches, which a grid of anything else does not give.
            if let total = printedTotal(text), chart.cellKind == .stitch || cellWords.contains(total.word), abs(total.count - pass.cells) > slack {
                miscounted.append(Finding(code: "self.count", message:
                    "\(name(i))'s words end with a total of \(total.count), but the chart has \(pass.cells) \(chart.cellKind.nounPlural) there."))
            }
        }
        let numbers = misnumbered(numbered).map {
            Finding(code: "self.row-number", message: "The words for \(name($0)) are labelled \(label(of: written[$0])).")
        }
        return blank + numbers + miscounted
    }

    /// What the grid itself gives. A shaped piece's ground is in the grid but is no stitch, so
    /// everything but the size leaves it out.
    private struct Grid {
        var cells = 0
        var counts: [String: Int] = [:]
        var singles: [String: Int] = [:]
        var changes: [Int] = []
        var meanChanges: Double { Double(changes.reduce(0, +)) / Double(max(changes.count, 1)) }
        var maxChanges: Int { changes.max() ?? 0 }

        init(_ chart: Chart) {
            for (i, entry) in chart.palette.enumerated() where chart.isStitched(colorIndex: i) {
                counts[entry.code] = 0
                singles[entry.code] = 0
            }
            for row in chart.runsByRow {
                // A run string may split a run ("2A1A"): the eye sees one.
                var joined: [(colorIndex: Int, count: Int)] = []
                for run in row where chart.isStitched(colorIndex: run.colorIndex) {
                    if let last = joined.last, last.colorIndex == run.colorIndex {
                        joined[joined.count - 1].count += run.count
                    } else {
                        joined.append((run.colorIndex, run.count))
                    }
                }
                for run in joined {
                    let code = chart.palette[run.colorIndex].code
                    cells += run.count
                    counts[code, default: 0] += run.count
                    if run.count == 1 { singles[code, default: 0] += 1 }
                }
                changes.append(max(0, joined.count - 1))
            }
        }
    }

    private static func number(_ value: JSONValue) -> Double? {
        switch value {
        case .int(let i): Double(i)
        case .double(let d): d
        default: nil
        }
    }

    private static func near(_ value: JSONValue, _ wanted: Double, within: Double = 0) -> Bool {
        number(value).map { abs($0 - wanted) <= within } ?? false
    }

    /// A colour the file leaves out is one it says nothing is worked in.
    private static func agrees(_ stated: JSONValue, _ byColor: [String: Int]) -> Bool {
        guard let stated = stated.objectValue, Set(stated.keys).isSubset(of: byColor.keys) else { return false }
        return byColor.allSatisfy { near(stated[$0.key] ?? .int(0), Double($0.value)) }
    }

    private static func changesAgree(_ stated: JSONValue, _ grid: Grid) -> Bool {
        guard let stated = stated.objectValue else { return false }
        if let mean = stated["mean"], !near(mean, grid.meanChanges, within: rounding) { return false }
        if let most = stated["max"], !near(most, Double(grid.maxChanges)) { return false }
        guard let perRow = stated["per_row"] else { return true }
        guard let rows = perRow.arrayValue, rows.count == grid.changes.count else { return false }
        return zip(rows, grid.changes).allSatisfy { near($0, Double($1)) }
    }

    private static func size(_ width: Double, _ height: Double, _ unit: String) -> String {
        "\(width.formatted()) × \(height.formatted()) \(unit)"
    }

    private static func statsFindings(_ chart: Chart) -> [Finding] {
        guard let stats = chart.document.stats?.objectValue, !stats.isEmpty else { return [] }
        let grid = Grid(chart)
        var out: [Finding] = []
        func ask(_ message: String) { out.append(Finding(code: "self.stats", message: message)) }

        for key in ["cells", "stitches"] {
            guard let stated = stats[key], !near(stated, Double(grid.cells)) else { continue }
            let said = number(stated).map { "says the chart has \($0.formatted()) \(chart.cellKind.nounPlural)" } ?? "gives no count of \(chart.cellKind.nounPlural)"
            ask("The file \(said), but it has \(grid.cells.formatted()).")
        }
        if let stated = stats["counts"], !agrees(stated, grid.counts) {
            ask("The file's count of stitches in each color isn't what the chart gives.")
        }
        if let stated = stats["single_stitch_runs"], !agrees(stated, grid.singles) {
            ask("The file's count of single-stitch runs isn't what the chart gives.")
        }
        if let stated = stats["color_changes_per_row"], !changesAgree(stated, grid) {
            ask("The file's count of color changes isn't what the chart gives.")
        }
        if let stated = stats["size_in"], let finished = chart.finishedSize {
            let perInch = finished.unit == "cm" ? 2.54 : 1
            // Two numbers and nothing else: "54, 46, wide" is no size.
            let listed = stated.arrayValue ?? []
            let pair = listed.count == 2 ? listed.compactMap(number) : []
            let matches = pair.count == 2 && abs(pair[0] - finished.width / perInch) <= rounding && abs(pair[1] - finished.height / perInch) <= rounding
            if !matches {
                let said = pair.count == 2 ? "says \(size(pair[0], pair[1], "in"))" : "gives no finished size"
                ask("The file \(said), but the chart and its gauge give \(size(finished.width, finished.height, finished.unit)).")
            }
        }
        return out
    }

    // MARK: written rows, and a manifest's chart entry

    /// The same for a written-rows document, whose entries carry their own `count`.
    public static func findings(rows document: RowsDocument) -> [Finding] {
        var blank: [Finding] = [], miscounted: [Finding] = [], numbered: [Numbered] = []
        func name(_ i: Int) -> String {
            let entry = document.entries[i]
            return entry.label.isEmpty ? "Row \(entry.from)" : entry.label
        }
        for (i, entry) in document.entries.enumerated() {
            guard !isBlank(entry.text) else {
                blank.append(Finding(code: "self.text", message: "\(name(i)) has no instructions written for it."))
                continue
            }
            if let printed = rowNumber(entry.text) {
                let low = printed.first - entry.from
                // "R 2 - R 26:" has to reach the entry's last row; "R 2:" only says where it starts.
                let high = printed.last > printed.first ? printed.last - (entry.to ?? entry.from) : low
                numbered.append(Numbered(index: i, label: printed, low: low, high: high))
            }
            if let total = printedTotal(entry.text), let count = entry.count, total.count != count {
                miscounted.append(Finding(code: "self.count", message:
                    "\(name(i))'s words end with a total of \(total.count), but it is listed with \(count) stitches."))
            }
        }
        let numbers = misnumbered(numbered).map {
            Finding(code: "self.row-number", message: "The words for \(name($0)) are labelled \(label(of: document.entries[$0].text)).")
        }
        return blank + numbers + miscounted
    }

    /// What a manifest's `charts[]` entry says about a chart, against the chart. Its yarn estimate is
    /// not compared: no grid gives one.
    public static func findings(entry: ManifestChart, chart: Chart) -> [Finding] {
        let grid = Grid(chart)
        var out: [Finding] = []
        func ask(_ message: String) { out.append(Finding(code: "self.stats", message: message)) }

        if entry.width != chart.width || entry.height != chart.height {
            ask("The pattern lists this chart as \(entry.width) × \(entry.height), but it is \(chart.width) × \(chart.height).")
        }
        if entry.colors != grid.counts.count {
            ask("The pattern lists \(entry.colors) colors for this chart, but it has \(grid.counts.count).")
        }
        if chart.cellKind == .stitch, entry.stitches != grid.cells {
            ask("The pattern lists \(entry.stitches.formatted()) stitches for this chart, but it has \(grid.cells.formatted()).")
        }
        if abs(entry.changesPerRow.mean - grid.meanChanges) > rounding || entry.changesPerRow.max != Double(grid.maxChanges) {
            ask("The pattern's count of color changes isn't what this chart gives.")
        }
        if let stated = entry.size, let finished = chart.finishedSize {
            let matches = stated.unit == finished.unit && abs(stated.width - finished.width) <= rounding && abs(stated.height - finished.height) <= rounding
            if !matches {
                ask("The pattern lists \(size(stated.width, stated.height, stated.unit)) for this chart, but it works out at \(size(finished.width, finished.height, finished.unit)).")
            }
        }
        return out
    }

    // MARK: a whole pattern

    /// Every sentence for a pattern, from the charts and written rows at hand, by id. Where there is
    /// more than one, each starts with the piece's or the chart's name.
    public static func sentences(manifest: PatternManifest, charts: [String: Chart], rows: [String: RowsDocument]) -> [String] {
        let pieces = manifest.pieces ?? []
        var out: [String] = []
        var said: Set<String> = []  // cells and stitches say one thing twice
        func add(_ findings: [Finding], from name: String?) {
            for finding in findings {
                let sentence = name.map { "\($0): \(finding.message)" } ?? finding.message
                if said.insert(sentence).inserted { out.append(sentence) }
            }
        }
        for entry in manifest.charts {
            guard let chart = charts[entry.id] else { continue }
            let name: String? = if pieces.count > 1 {
                pieces.first(where: { $0.chart == entry.id })?.title
            } else if manifest.charts.count > 1 {
                "\(entry.variant) · \(entry.gaugeKey)"
            } else {
                nil
            }
            add(findings(entry: entry, chart: chart) + findings(chart: chart), from: name)
        }
        for piece in pieces {
            guard let id = piece.rowsID, let document = rows[id] else { continue }
            add(findings(rows: document), from: pieces.count > 1 ? piece.title : nil)
        }
        return out
    }
}
