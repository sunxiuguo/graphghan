import Foundation

/// How far the picture of a chart and its written rows agree. Mirrors graphghan.evidence: the same
/// questions for the same readings, held together by `fixtures/verify/evidence.json`.
///
/// Each reading is a witness, and neither is the truth: this says where they differ and which single
/// cause explains it, and never picks a side. A strip of a chart and a key with colours of its own are
/// the Python importer's alone: the phone reads whole charts, and a key it reads prints no hex.
public enum Evidence {
    static let corners = ["bottom-right", "bottom-left", "top-right", "top-left"]

    /// The grid is palette indexes, top row first; the rows are in working order, in the key's `codes`.
    /// `colours` names the picture's own colours for a person. `ground` may be a shaped piece's
    /// background, which no row mentions: it counts as one only when the rows fit better that way.
    /// `unread` rows are on the pages but were not read; `unreadRows` are the numbers of those whose
    /// number is known.
    public static func compare(grid: [UInt8], width: Int, height: Int, rows: [RowsChart.Row], codes: [String],
                               colours: [String], row1: String = "bottom-right", ground: UInt8? = nil, unread: Int = 0,
                               unreadRows: Set<Int> = []) -> Comparison {
        guard !rows.isEmpty, width > 0, height > 0, grid.count == width * height else { return Comparison() }
        let chart = PictureChart(grid: grid, width: width, height: height, codes: codes, colours: colours)
        var (usable, findings) = chart.usable(rows, unread: unread, unreadRows: unreadRows)
        if let tall = chart.heightQuestion(rows, unread: unread, unreadRows: unreadRows) {
            return Comparison(findings: findings.filter { $0.code == "src.total" } + [tall])
        }
        usable.removeAll { r in findings.contains { $0.row == r.row } }
        let grounds: [UInt8?] = ground == nil ? [nil] : [nil, ground]
        func best(_ fits: [Fit]) -> Fit? {
            // The first of equals: the likeliest mistake is tried first.
            fits.dropFirst().reduce(fits.first) { a, b in a.map { b.worth > $0.worth ? b : $0 } }
        }
        guard let stated = best(grounds.map { chart.fit(usable, Layout(corner: row1, turns: true), ground: $0) }), stated.seen > 0 else {
            return Comparison(findings: findings)
        }
        let others = corners.filter { $0 != row1 }
        let layouts = [Layout(corner: row1, turns: true)] + others.map { Layout(corner: $0, turns: true) }
            + ([row1] + others).map { Layout(corner: $0, turns: false) }
        let fits = layouts.flatMap { layout in grounds.map { chart.fit(usable, layout, ground: $0) } }
        guard let likeliest = best(fits) else { return Comparison(findings: findings) }
        // One misreading of the whole chart, only when it explains most of what the stated reading leaves
        // over: rows read one way agree with half of any corner.
        if likeliest.exact.count * 2 > stated.seen + stated.exact.count {
            return Comparison(findings: findings + chart.wholeQuestions(likeliest, stated: stated, row1: row1),
                              pairing: likeliest.pairing, ground: likeliest.ground)
        }
        // Only now: a shaped piece read from the wrong corner has rows of the wrong width too.
        if stated.ground == nil, let wide = chart.widthQuestion(usable) {
            return Comparison(findings: findings + [wide])
        }
        let alike = fits.map(\.alike).max() ?? 0
        if alike * 2 < stated.seen {
            let message = "The rows and the picture don't look like the same chart: at most \(alike) of \(stated.seen) rows are close, whichever corner row 1 starts in."
            return Comparison(findings: findings + [Finding(code: "src.unrelated", message: message)])
        }
        findings += chart.rowQuestions(usable, stated)
        // `sort` need not keep equals in order, and no two of these share a row.
        findings.sort { ($0.row ?? 0) < ($1.row ?? 0) }
        findings += chart.sharedColours(stated)
        return Comparison(findings: findings, compared: (stated.exact + stated.differ + Array(stated.unfit.keys)).sorted(),
                          pairing: stated.pairing, ground: stated.ground)
    }
}

/// What comparing the two readings came to.
public struct Comparison: Sendable, Equatable {
    public var findings: [Finding] = []
    /// Row numbers, whether or not they agree.
    public var compared: [Int] = []
    /// The picture's colour -> the key's. Empty when nothing says which is which.
    public var pairing: [Int: Int] = [:]
    /// The picture's colour that is a shaped piece's background, if it is one.
    public var ground: UInt8?

    public init(findings: [Finding] = [], compared: [Int] = [], pairing: [Int: Int] = [:], ground: UInt8? = nil) {
        self.findings = findings
        self.compared = compared
        self.pairing = pairing
        self.ground = ground
    }

    /// The questions about the chart as a whole. Two colours under one code can come with rows of their own;
    /// the others explain every row at once.
    public var whole: [Finding] { findings.filter { $0.row == nil } }
}

/// How the rows are laid on the grid: where row 1 starts, and whether the work turns after a row.
struct Layout {
    let corner: String
    let turns: Bool

    func y(_ row: Int, height: Int) -> Int { RowsChart.gridRow(row: row, height: height, row1: corner) }
    func readsRightToLeft(_ row: Int) -> Bool { RowsChart.readsRightToLeft(row: turns ? row : 1, row1: corner) }
}

struct Fit {
    let layout: Layout
    let ground: UInt8?
    var pairing: [Int: Int] = [:]
    var exact: [Int] = []
    var differ: [Int] = []
    /// A row that does not have its picture row's stitches -> how many that has.
    var unfit: [Int: Int] = [:]
    var alike = 0

    var seen: Int { exact.count + differ.count + unfit.count }
    var worth: (Int, Int) { (exact.count, alike) }
}

/// The picture, and every question that can be asked of rows laid on it.
struct PictureChart {
    let grid: [UInt8]
    let width: Int
    let height: Int
    let codes: [String]
    let colours: [String]

    func colour(_ g: Int) -> String { colours.indices.contains(g) ? colours[g] : "colour \(g + 1)" }

    static func stitches(_ n: Int) -> String { n == 1 ? "1 stitch" : "\(n) stitches" }
    static func words(_ corner: String) -> String { corner.replacingOccurrences(of: "-", with: " ") }

    /// The rows that can be laid on a grid at all, once each, and what is wrong with the rest.
    func usable(_ rows: [RowsChart.Row], unread: Int, unreadRows: Set<Int>) -> ([RowsChart.Row], [Finding]) {
        var findings: [Finding] = []
        var printed: [Int: Int] = [:]
        for r in rows { printed[r.row, default: 0] += 1 }
        for (n, times) in printed.sorted(by: { $0.key < $1.key }) {
            if times > 1 {
                findings.append(Finding(code: "src.row", message: "Row \(n) is written \(times) times.", row: n))
            } else if n > height || n < 1 {
                findings.append(Finding(code: "src.row", message: "Row \(n) is past the picture's \(height) rows.", row: n))
            }
        }
        let missing = (1...height).filter { printed[$0] == nil && !unreadRows.contains($0) }
        if missing.count > unread - unreadRows.count {
            findings += missing.map { Finding(code: "src.row", message: "Row \($0) isn't among the written rows.", row: $0) }
        }
        let single = rows.filter { printed[$0.row] == 1 && (1...height).contains($0.row) }
        let known = Set(codes)
        for r in single {
            if let total = r.total, total != r.stitches {
                let message = "Row \(r.row) is written as \(Self.stitches(r.stitches)), but ends with a total of \(total)."
                findings.append(Finding(code: "src.total", message: message, row: r.row))
            } else if let unknown = r.runs.first(where: { !known.contains($0.code) }) {
                findings.append(Finding(code: "src.row", message: "Row \(r.row) uses \(unknown.code), which isn't in the colour key.", row: r.row))
            }
        }
        return (single, findings)
    }

    /// Another number of rows than the picture's. One row number read wrong leaves its own number out, so
    /// it is that row's question and not this one.
    func heightQuestion(_ rows: [RowsChart.Row], unread: Int, unreadRows: Set<Int>) -> Finding? {
        let numbers = Set(rows.map(\.row)).union(unreadRows)  // an unread row still counts as written
        let past = numbers.filter { $0 > height }.count
        let missing = height - (numbers.count - past)
        let misread = past > 0 && past <= missing && past * 4 <= numbers.count
        let short = past == 0 && !numbers.contains(height) && missing > unread - unreadRows.count
        guard (past > 0 && !misread) || short, let last = numbers.max() else { return nil }
        return Finding(code: "src.dimensions", message: "The pattern writes \(last) rows, but the picture has \(height).")
    }

    func widthQuestion(_ rows: [RowsChart.Row]) -> Finding? {
        var counts: [Int: Int] = [:]
        for r in rows { counts[r.stitches - width, default: 0] += 1 }
        guard rows.count >= 2, let (off, many) = counts.first(where: { $0.value * 2 > rows.count }), off != 0 else { return nil }
        let which = many == rows.count ? "Every written row is" : "\(many) of \(rows.count) written rows are"
        return Finding(code: "src.dimensions", message: "\(which) \(Self.stitches(abs(off))) \(off > 0 ? "longer" : "shorter") than the picture, which is \(width) wide.")
    }

    /// The rows laid on the picture this way, and its colours paired with the key's by which code the
    /// rows put on most of each one's cells.
    func fit(_ rows: [RowsChart.Row], _ layout: Layout, ground: UInt8?) -> Fit {
        var fit = Fit(layout: layout, ground: ground)
        var index: [String: Int] = [:]
        for (i, code) in codes.enumerated() where index[code] == nil { index[code] = i }
        var laid = [Int](repeating: -1, count: width * height)
        var lines: [(row: Int, y: Int)] = []
        for r in rows {
            let y = layout.y(r.row, height: height)
            var columns = Array(0..<width)
            if let ground, r.stitches != width { columns = columns.filter { grid[y * width + $0] != ground } }
            // Before the runs are written out: a misread count can be a million.
            guard columns.count == r.stitches else { fit.unfit[r.row] = columns.count; continue }
            var cells = r.runs.flatMap { [Int](repeating: index[$0.code] ?? -1, count: $0.count) }
            if layout.readsRightToLeft(r.row) { cells.reverse() }
            for (x, c) in zip(columns, cells) { laid[y * width + x] = c }
            lines.append((r.row, y))
        }
        fit.pairing = pair(laid, ground: ground)
        for (row, y) in lines {
            let same = (0..<width).filter { x in
                let said = laid[y * width + x]  // a shaped row says nothing about the background
                return said < 0 || fit.pairing[Int(grid[y * width + x])] == said
            }.count
            if same == width { fit.exact.append(row) } else { fit.differ.append(row) }
            // Nine cells in ten the same: a misread cell or two, not another row.
            if same * 10 >= width * 9 { fit.alike += 1 }
        }
        return fit
    }

    private func pair(_ laid: [Int], ground: UInt8?) -> [Int: Int] {
        var counts: [Int: [Int]] = [:]
        for (i, k) in laid.enumerated() where k >= 0 && grid[i] != ground {
            counts[Int(grid[i]), default: [Int](repeating: 0, count: codes.count)][k] += 1
        }
        var pairing: [Int: Int] = [:]
        var votes: [Int: Int] = [:]
        for (g, count) in counts {
            let most = count.max() ?? 0
            pairing[g] = count.firstIndex(of: most) ?? 0
            votes[g] = most
        }
        // A colour drawn only where a row was misread takes that row's code. When the key has one code to
        // spare and the picture one colour too many, they are each other's.
        let twice = pairing.keys.filter { g in
            pairing.contains { $0.value == pairing[g] && votes[$0.key, default: 0] > votes[g, default: 0] }
        }
        let spare = Set(codes.indices).subtracting(pairing.values)
        if twice.count == 1, spare.count == 1, let k = spare.first { pairing[twice[0]] = k }
        return pairing
    }

    /// What is different about the reading that fits: the corner, or the direction.
    func wholeQuestions(_ best: Fit, stated: Fit, row1: String) -> [Finding] {
        let start = Self.words(best.layout.corner)
        let score = "\(best.exact.count) of \(stated.seen) rows match exactly that way, and \(stated.exact.count) from the \(Self.words(row1))"
        var out: [Finding] = []
        if !best.layout.turns {
            let way = best.layout.readsRightToLeft(1) ? "right to left" : "left to right"
            out.append(Finding(code: "src.direction", message: "The rows match the picture if every row is read \(way), starting at the \(start): \(score).",
                               corner: best.layout.corner, everyRow: way))
        } else if best.layout.corner != row1 {
            out.append(Finding(code: "src.corner", message: "The rows match the picture better if row 1 starts at the \(start): \(score).",
                               corner: best.layout.corner))
        }
        return out + sharedColours(best)
    }

    /// Colours the picture tells apart and the rows do not.
    func sharedColours(_ fit: Fit) -> [Finding] {
        Dictionary(grouping: fit.pairing.keys.sorted()) { fit.pairing[$0] ?? 0 }
            .filter { $0.value.count > 1 }
            .sorted { $0.key < $1.key }
            .map { k, several in
                Finding(code: "src.colours", message: "The picture has \(several.map(colour).joined(separator: " and ")) where the rows say \(codes[k]).")
            }
    }

    /// A line of the picture in working order, in the key's codes; a colour nothing paired is nil.
    func drawn(_ row: Int, _ layout: Layout, pairing: [Int: Int], ground: UInt8?) -> [(code: String?, count: Int)] {
        let y = layout.y(row, height: height)
        var line = grid[(y * width)..<((y + 1) * width)].filter { $0 != ground }
        if layout.readsRightToLeft(row) { line.reverse() }
        var runs: [(code: String?, count: Int)] = []
        for g in line {
            let code = pairing[Int(g)].map { codes[$0] }
            if let last = runs.last, last.code == code { runs[runs.count - 1].count += 1 } else { runs.append((code, 1)) }
        }
        return runs
    }

    func rowQuestions(_ rows: [RowsChart.Row], _ fit: Fit) -> [Finding] {
        rows.compactMap { r in
            if let wanted = fit.unfit[r.row] {
                return Finding(code: "src.row", message: "Row \(r.row) is written as \(Self.stitches(r.stitches)), but drawn as \(wanted).", row: r.row)
            }
            guard fit.differ.contains(r.row) else { return nil }
            let picture = drawn(r.row, fit.layout, pairing: fit.pairing, ground: fit.ground).map { "\($0.count) \($0.code ?? "?")" }
            let written = r.runs.map { "\($0.count) \($0.code)" }
            return Finding(code: "src.row", message: "Row \(r.row) is drawn as \(picture.joined(separator: ", ")) and written as \(written.joined(separator: ", ")).", row: r.row)
        }
    }
}
