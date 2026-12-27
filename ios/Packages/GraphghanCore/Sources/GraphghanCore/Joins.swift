import Foundation

/// One stretch of an edge: which piece, which of its edges, and how far along it (docs/chart-format.md
/// §Joins). The words are kept as written, so that one this version doesn't know is refused by name and
/// not as a file that couldn't be read.
public struct JoinStretch: Decodable, Sendable, Equatable, Hashable {
    public let piece: String
    public let edge: String
    public let from: Int?
    public let to: Int?
    public let fromStitch: Int?
    public let toStitch: Int?
    public let copy: Int?
    enum CodingKeys: String, CodingKey { case piece, edge, from, to, copy, fromStitch = "from_stitch", toStitch = "to_stitch" }
}

/// Two sides an assembly step puts together, each the stretches along it in the order they are sewn.
public struct Join: Decodable, Sendable, Equatable, Hashable {
    public let a: [JoinStretch]
    public let b: [JoinStretch]
    /// `stitch` or `length`; nil when the pattern doesn't say.
    public let match: String?
    /// `eased` or `adjusted`.
    public let fit: String?
    /// A ring, a buckle, a clip or a zipper holds the two sides, and no seam does.
    public let hardware: Bool?
}

/// What a join can measure of one piece. `why` says why it can be nothing at all.
struct JoinBody: Sendable, Equatable {
    struct Entry: Sendable, Equatable {
        let from: Int
        let to: Int?
        let count: Int?
    }
    enum Shape: Sendable, Equatable {
        /// A chart: for each row from row 1, the columns its stitches start at and stop before.
        case spans([Range<Int>])
        /// A written piece's entries; the last is open-ended when it has no `to`.
        case entries([Entry])
        case unknown(why: String)
    }
    /// One stitch across and one row up, in centimetres, and the unit the pattern measures in.
    struct Size: Sendable, Equatable {
        let across: Double
        let up: Double
        let unit: String
    }

    static let notRows = "isn't worked in rows of stitches"
    static let noOrder = "doesn't work its rows one after another"
    static let notRead = "couldn't be read"

    let title: String
    let make: Int
    let shape: Shape
    let size: Size?

    init(title: String, make: Int = 1, shape: Shape, size: Size? = nil) {
        self.title = title
        self.make = make
        self.shape = shape
        self.size = size
    }

    /// A chart piece.
    init(title: String, make: Int = 1, chart: Chart) {
        guard ["rows", "tunisian"].contains(chart.document.techniqueType), chart.cellKind == .stitch else {
            self.init(title: title, make: make, shape: .unknown(why: Self.notRows))
            return
        }
        guard let upwards = Self.upwards(chart) else {
            self.init(title: title, make: make, shape: .unknown(why: Self.noOrder))
            return
        }
        var spans: [Range<Int>] = (0 ..< chart.height).map { y in
            let worked = (0 ..< chart.width).filter { chart.isStitched(colorIndex: chart.cell(x: $0, y: y)) }
            return (worked.first ?? 0) ..< (worked.last.map { $0 + 1 } ?? 0)
        }
        if upwards { spans.reverse() }
        self.init(title: title, make: make, shape: .spans(spans), size: chart.sizeDerives ? Size(chart.document.gauge) : nil)
    }

    /// Whether row 1 is the grid's last row. The passes say so where a chart lists them. Nil when they
    /// don't work the rows one after another.
    private static func upwards(_ chart: Chart) -> Bool? {
        guard let passes = try? WorkSequence(chart: chart).passes else { return nil }
        // Tunisian works each row there and back; coming back to a row later is another order.
        var worked: [Int] = []
        for pass in passes {
            guard let y = pass.gridRow else { return nil }
            if worked.last != y { worked.append(y) }
        }
        let down = Array(0 ..< chart.height)
        if worked == Array(down.reversed()) { return true }  // a chart of one row is both
        return worked == down ? false : nil
    }

    /// A written piece.
    init(piece: ManifestPiece, rows: RowsDocument) {
        let rounds = rows.entries.contains { Self.isRound($0.label) || Self.isRound($0.text) }
        guard !rounds else {
            self.init(title: piece.title, make: piece.make, shape: .unknown(why: Self.notRows))
            return
        }
        let gauge = rows.gauge.flatMap { ($0.unit ?? "stitches") == "stitches" ? $0 : nil }
        self.init(title: piece.title, make: piece.make,
                  shape: .entries(rows.entries.map { Entry(from: $0.from, to: $0.to, count: $0.count) }), size: gauge.map(Size.init))
    }

    private static func isRound(_ text: String) -> Bool {
        text.range(of: "^\\s*(?:rounds?|rnds?)\\b", options: [.regularExpression, .caseInsensitive]) != nil
    }

    var why: String? {
        if case .unknown(let why) = shape { return why }
        return nil
    }

    /// How many rows it has; nil when nobody can say.
    var rows: Int? {
        switch shape {
        case .spans(let spans): spans.count
        case .entries(let entries): entries.last?.to
        case .unknown: nil
        }
    }

    /// How many rows it surely has: all of them, or as far as an open-ended piece's last entry starts.
    var statedRows: Int? {
        if case .entries(let entries) = shape { return rows ?? entries.last?.from }
        return rows
    }

    func stitches(row: Int) -> Int? {
        switch shape {
        case .spans(let spans): spans.indices.contains(row - 1) ? spans[row - 1].count : nil
        case .entries(let entries): entries.first { $0.from <= row && row <= ($0.to ?? .max) }?.count
        case .unknown: nil
        }
    }

    /// From one row of a side edge to the next: how many times, how far the edge moves in stitches, and
    /// whether that is known to be at most one.
    struct Step: Equatable { let times: Int; let by: Double; let counts: Bool }

    /// The steps between two rows of a side, or nil when a written row there states no count.
    func steps(edge: String, from first: Int, to last: Int) -> [Step]? {
        switch shape {
        case .unknown:
            return nil
        case .spans(let spans):
            guard first < last else { return [] }
            return (first ..< last).map { row in
                let (now, before) = (spans[row], spans[row - 1])
                let step = edge == "left" ? abs(now.lowerBound - before.lowerBound) : abs(now.upperBound - before.upperBound)
                return Step(times: 1, by: Double(step), counts: step <= 1)
            }
        case .entries(let entries):
            var out: [Step] = []
            var before: Int?
            for entry in entries {
                let (low, high) = (max(entry.from, first), min(entry.to ?? last, last))
                guard low <= high else { continue }
                guard let count = entry.count else { return nil }
                // Only the count is written down, so either side may have moved, or both by half.
                if let before { out.append(Step(times: 1, by: Double(abs(count - before)) / 2, counts: abs(count - before) <= 1)) }
                if high > low { out.append(Step(times: high - low, by: 0, counts: true)) }
                before = count
            }
            return out
        }
    }
}

extension JoinBody.Size {
    static let centimetres = ["cm": 1.0, "in": 2.54]
    init(_ gauge: ChartDocument.Gauge) {
        let side = gauge.over.value * (Self.centimetres[gauge.over.unit] ?? 1)
        self.init(across: side / gauge.stitches, up: side / gauge.rows, unit: gauge.over.unit)
    }
}

/// How the pieces of a pattern go together (#271). Mirrors graphghan.joins: the same checks in the same
/// order, held together by `fixtures/verify/joins.json`. Only `join.place` refuses, which
/// `PatternBundle.read` throws.
public enum Joins {
    /// Something wrong with a join, or likely to be, and which step and join it is about.
    public struct Found: Equatable, Sendable {
        public let code: String
        public let message: String
        public let step: Int?
        public let join: Int?
    }

    /// Something nobody looked at, and why.
    public struct Unchecked: Equatable, Hashable, Sendable {
        public let code: String
        public let message: String
    }

    public struct Report: Equatable, Sendable {
        public let findings: [Found]
        public let notChecked: [Unchecked]
        public init(findings: [Found] = [], notChecked: [Unchecked] = []) {
            self.findings = findings
            self.notChecked = notChecked
        }
        /// The line that says the seams weren't checked, and which pages show them; nil when every step
        /// says what it joins.
        public var seams: String? { notChecked.first { $0.code == "join.seams" }?.message }
    }

    /// How much longer one edge may be before a seam by length is worth a second look.
    static let longer = 1.15
    /// So that 23 rows against 20 is 15% to every reader, however its floating point rounds.
    private static let slack = 1 + 1e-9
    private static let stitchEdges = ["first", "last"], rowEdges = ["left", "right"]

    /// A whole pattern, from the charts and written rows at hand, by id. A piece whose file isn't here has
    /// nothing to measure.
    public static func check(manifest: PatternManifest, charts: [String: Chart], rows: [String: RowsDocument]) -> Report {
        check(manifest: manifest, charts: charts) { $0.rowsID.flatMap { rows[$0] } }
    }

    /// The same with each piece's own written rows: two files can share an id and differ in what is not in
    /// it, their labels and gauge.
    static func check(manifest: PatternManifest, charts: [String: Chart], rows: (ManifestPiece) -> RowsDocument?) -> Report {
        // A manifest from the site was never checked, and one that doesn't hold together has no joins to look at.
        guard (try? PatternBundle.validate(manifest)) != nil else { return Report() }
        guard let pieces = manifest.pieces else {
            let chart = manifest.defaultChart.flatMap { charts[$0.id] }
            let body = chart.map { JoinBody(title: manifest.title, chart: $0) }
                ?? JoinBody(title: manifest.title, shape: .unknown(why: JoinBody.notRead))
            return check(steps: manifest.assembly, pieces: [("chart", body)])
        }
        return check(steps: manifest.assembly, pieces: pieces.map { piece in
            if let chart = piece.chart.flatMap({ charts[$0] }) { return (piece.id, JoinBody(title: piece.title, make: piece.make, chart: chart)) }
            if let document = rows(piece) { return (piece.id, JoinBody(piece: piece, rows: document)) }
            return (piece.id, JoinBody(title: piece.title, make: piece.make, shape: .unknown(why: JoinBody.notRead)))
        })
    }

    // MARK: what the manifest alone can say

    private static func name(_ steps: [AssemblyStep], _ i: Int) -> String {
        let title = steps[i].title.trimmingCharacters(in: .whitespacesAndNewlines)
        return title.isEmpty ? "Step \(i + 1)" : title
    }

    private static func list(_ names: [String]) -> String {
        names.count < 2 ? names.first ?? "" : "\(names.dropLast().joined(separator: ", ")) and \(names[names.count - 1])"
    }

    /// Why a join means nothing in a pattern with these pieces, without looking inside any of them. `make`
    /// is how many of each there are.
    private static func wrong(_ join: Join, make: [String: Int]) -> String? {
        if let match = join.match, !["stitch", "length"].contains(match) { return "“\(match)” is no way to match two edges" }
        if let fit = join.fit, !["eased", "adjusted"].contains(fit) { return "“\(fit)” is no way to make two edges fit" }
        guard !join.a.isEmpty, !join.b.isEmpty else { return "one side names no edge" }
        for s in join.a + join.b {
            guard let copies = make[s.piece] else { return "it names a piece “\(s.piece)” that the pattern doesn't have" }
            if let copy = s.copy, copy < 1 || copy > copies { return "it names copy \(copy) of “\(s.piece)”, which is made \(copies) times" }
            guard (stitchEdges + rowEdges + ["face"]).contains(s.edge) else { return "“\(s.edge)” is no edge of a piece" }
            if s.edge != "face", s.fromStitch != nil || s.toStitch != nil { return "only a face has a stitch to start and end at" }
            if [s.from, s.to, s.fromStitch, s.toStitch].contains(where: { $0.map { $0 < 1 } ?? false }) {
                return "rows and stitches are counted from 1"
            }
            if let from = s.from, let to = s.to, from > to { return "it goes from \(from) to \(to), which is backwards" }
        }
        return nil
    }

    /// The first join that means nothing, whatever is in the files.
    static func malformed(_ manifest: PatternManifest) -> String? {
        let make = manifest.pieces.map { Dictionary($0.map { ($0.id, $0.make) }, uniquingKeysWith: { first, _ in first }) } ?? ["chart": 1]
        for (i, step) in manifest.assembly.enumerated() {
            for join in step.joins ?? [] {
                if let why = wrong(join, make: make) { return "\(name(manifest.assembly, i)): this join can't be read, because \(why)." }
            }
        }
        return nil
    }

    // MARK: what the pieces say

    /// Why an edge has no count or no length: said to the maker, and never a finding.
    private struct Unknown: Error { let why: String }

    private static func plural(_ n: Int, _ one: String, _ many: String) -> String { "\(n) \(n == 1 ? one : many)" }

    /// What this stretch names that its piece does not have, and what it names that nobody can look for.
    private static func place(_ s: JoinStretch, _ body: JoinBody) -> (wrong: String?, unsaid: String?) {
        let title = body.title, rows = body.rows
        let end = [s.from, s.to].compactMap { $0 }.max()
        var named: [(stitch: Int, row: Int?)] = [], unsaid: String?
        if stitchEdges.contains(s.edge) {
            if let end { named = [(end, s.edge == "first" ? 1 : rows)] }
        } else {
            if let end, end > body.statedRows ?? 0 {
                if let rows { return ("it names row \(end), but \(title) has \(plural(rows, "row", "rows"))", nil) }
                unsaid = "\(title) \(body.why ?? "has no last row"), so row \(end) wasn't looked for"
            }
            if let stitch = s.fromStitch { named.append((stitch, s.from ?? 1)) }
            if let stitch = s.toStitch { named.append((stitch, s.to ?? rows)) }
        }
        for (stitch, row) in named {
            guard let row, let has = body.stitches(row: row) else {
                let why = body.why ?? row.map { "states no stitch count for row \($0)" } ?? "has no last row"
                unsaid = unsaid ?? "\(title) \(why), so stitch \(stitch) wasn't looked for"
                continue
            }
            if stitch > has {
                return ("it names stitch \(stitch) of row \(row), but \(title) has \(plural(has, "stitch", "stitches")) there", nil)
            }
        }
        return (nil, unsaid)
    }

    /// The first and last row or stitch of a stretch, once the piece is known to have both.
    private static func reach(_ s: JoinStretch, _ body: JoinBody) throws -> (first: Int, last: Int) {
        if let why = body.why { throw Unknown(why: "\(body.title) \(why)") }
        if s.edge == "face" { throw Unknown(why: "it is sewn to the face of \(body.title)") }
        // An open-ended piece still has its first row, and its sides as far as it is written.
        let noEnd = Unknown(why: "\(body.title) has no last row")
        if rowEdges.contains(s.edge) {
            if let to = s.to, to <= body.statedRows ?? 0 { return (s.from ?? 1, to) }
            guard let rows = body.rows else { throw noEnd }
            return (s.from ?? 1, s.to ?? rows)
        }
        guard let row = s.edge == "first" ? 1 : body.rows else { throw noEnd }
        guard let most = body.stitches(row: row) else { throw Unknown(why: "\(body.title) states no stitch count for row \(row)") }
        return (s.from ?? 1, s.to ?? most)
    }

    private static func steps(_ s: JoinStretch, _ body: JoinBody, _ first: Int, _ last: Int) throws -> [JoinBody.Step] {
        guard let steps = body.steps(edge: s.edge, from: first, to: last) else {
            throw Unknown(why: "\(body.title) doesn't state every row's stitch count")
        }
        return steps
    }

    /// The stitches and row ends along one side.
    private static func count(_ side: [JoinStretch], _ bodies: [String: JoinBody]) throws -> Int {
        var total = 0
        for s in side {
            guard let body = bodies[s.piece] else { continue }
            let (first, last) = try reach(s, body)
            if rowEdges.contains(s.edge), try !steps(s, body, first, last).allSatisfy(\.counts) {
                let moves = if case .spans = body.shape { "moves" } else { "may move" }
                throw Unknown(why: "the edge of \(body.title) \(moves) by more than one stitch in a row")
            }
            total += last - first + 1
        }
        return total
    }

    /// One side in centimetres at its pieces' gauges, along the slope where it is shaped.
    static func length(_ side: [JoinStretch], _ bodies: [String: JoinBody]) throws -> Double {
        var total = 0.0
        for s in side {
            guard let body = bodies[s.piece] else { continue }
            let (first, last) = try reach(s, body)
            guard let size = body.size else { throw Unknown(why: "\(body.title) has no gauge for its stitches") }
            if stitchEdges.contains(s.edge) {
                total += Double(last - first + 1) * size.across
            } else {
                total += size.up
                for step in try steps(s, body, first, last) {
                    let along = step.by * size.across
                    total += Double(step.times) * (size.up * size.up + along * along).squareRoot()
                }
            }
        }
        return total
    }

    private enum Compared { case fine, found(String, String), not(String, String) }

    private static func called(_ body: JoinBody, _ copy: Int?) -> String {
        guard let copy, body.make > 1 else { return body.title }
        return "\(body.title) \(copy)"
    }

    private static func names(_ side: [JoinStretch], _ bodies: [String: JoinBody]) -> [String] {
        var out: [String] = []
        for s in side {
            guard let body = bodies[s.piece] else { continue }
            let name = called(body, s.copy)
            if !out.contains(name) { out.append(name) }
        }
        return out
    }

    /// Whether the two sides of a well-placed join agree. The sentences lack the step's name.
    private static func compare(_ join: Join, _ bodies: [String: JoinBody]) -> Compared {
        if join.hardware == true { return .fine }
        let one = names(join.a, bodies), other = names(join.b, bodies)
        let a = list(one), b = list(other)
        let has = one.count == 1 ? "has" : "have", have = other.count == 1 ? "has" : "have"
        let stitches = join.match == "stitch"
        let code = stitches ? "join.count" : "join.length"
        if join.match == nil { return .not(code, "the pattern doesn't say whether the edges meet stitch for stitch or by length, so they weren't compared.") }
        if join.fit == "adjusted" { return .not(code, "rows are added or undone until it fits, so the edges weren't compared.") }
        if join.fit == "eased", !stitches { return .not(code, "one side is stretched or gathered to fit, so the lengths weren't compared.") }
        do {
            if stitches {
                let one = try count(join.a, bodies), other = try count(join.b, bodies)
                return one == other ? .fine : .found(code, "it is joined stitch for stitch, but \(a) \(has) \(one) there and \(b) \(have) \(other).")
            }
            let one = try length(join.a, bodies), other = try length(join.b, bodies)
            guard max(one, other) > min(one, other) * longer * slack else { return .fine }
            let unit = join.a.first.flatMap { bodies[$0.piece]?.size?.unit } ?? "cm"
            func said(_ x: Double) -> String {
                let text = String(format: "%.1f", x / (JoinBody.Size.centimetres[unit] ?? 1))
                return "\(text.hasSuffix(".0") ? String(text.dropLast(2)) : text) \(unit)"
            }
            return .found(code, "the edge on \(a) is about \(said(one)), but on \(b) it is about \(said(other)).")
        } catch {
            let why = (error as? Unknown)?.why ?? "\(error)"
            return .not(code, "the \(stitches ? "stitches weren't counted" : "lengths weren't compared"), because \(why).")
        }
    }

    private struct Node: Hashable { let piece: String; let copy: Int }

    /// The pieces no join holds to the rest, when every step says what it joins. A copy no join names goes
    /// with its piece's other copies, wherever a join names the piece and no copy.
    private static func loose(_ joins: [Join], _ pieces: [(id: String, body: JoinBody)]) -> [String] {
        var named: [String: Set<Int>] = [:]
        var whole = Set<String>()
        for s in joins.flatMap({ $0.a + $0.b }) {
            if let copy = s.copy { named[s.piece, default: []].insert(copy) } else { whole.insert(s.piece) }
        }
        // A million copies need no node each: those nobody names are one, or two when nothing holds them.
        var nodes: [Node] = [], titles: [Node: String] = [:], ofPiece: [String: [Node]] = [:]
        func add(_ node: Node, _ title: String) {
            nodes.append(node)
            titles[node] = title
            ofPiece[node.piece, default: []].append(node)
        }
        for (id, body) in pieces {
            let copies = (named[id] ?? []).sorted()
            for copy in copies { add(Node(piece: id, copy: copy), called(body, copy)) }
            let rest = body.make - copies.count
            guard rest > 0 else { continue }
            let others: String = if copies.isEmpty {
                body.title
            } else if rest == 1, let left = (1 ... body.make).first(where: { !copies.contains($0) }) {
                called(body, left)
            } else {
                "\(rest) of \(body.title)"
            }
            for k in 0 ..< min(rest, whole.contains(id) ? 1 : 2) { add(Node(piece: id, copy: -k), others) }
        }
        var group = Dictionary(uniqueKeysWithValues: nodes.map { ($0, $0) })
        func root(_ node: Node) -> Node {
            var n = node
            while let next = group[n], next != n {
                group[n] = group[next]
                n = next
            }
            return n
        }
        for join in joins {
            let held = (join.a + join.b).flatMap { s in (ofPiece[s.piece] ?? []).filter { s.copy == nil || s.copy == $0.copy } }
            guard let first = held.first else { continue }
            for node in held.dropFirst() { group[root(node)] = root(first) }
        }
        var order: [Node] = [], groups: [Node: [String]] = [:]
        for node in nodes {
            let r = root(node)
            if groups[r] == nil { order.append(r) }
            groups[r, default: []].append(node.piece)
        }
        guard order.count > 1, let size = groups.values.map(\.count).max(),
              let most = order.first(where: { groups[$0]?.count == size }) else { return [] }
        // A pair of slippers is two alike, and nothing joins one to the other.
        if size > 1, Set(groups.values.map { $0.sorted() }).count == 1 { return [] }
        var out: [String] = []
        for node in nodes where root(node) != most {
            if let title = titles[node], !out.contains(title) { out.append(title) }
        }
        return out
    }

    private static func pages(_ steps: [AssemblyStep]) -> String {
        let pages = Set(steps.flatMap(\.pages)).sorted()
        guard let first = pages.first, let last = pages.last else { return "" }
        let named = if pages.count == 1 { "page \(first)" } else if first > 0, last - first == pages.count - 1 { "pages \(first) to \(last)" } else { "pages \(list(pages.map(String.init)))" }
        return " The pattern shows it on \(named)."
    }

    /// Everything about how these pieces go together, in the pattern's order. Nothing at all for a pattern
    /// that is one piece.
    static func check(steps: [AssemblyStep], pieces: [(id: String, body: JoinBody)]) -> Report {
        let several = pieces.count > 1 || pieces.contains { $0.body.make > 1 }
        guard several || steps.contains(where: { !($0.joins ?? []).isEmpty }) else { return Report() }
        let bodies = Dictionary(pieces.map { ($0.id, $0.body) }, uniquingKeysWith: { first, _ in first })
        var findings: [Found] = [], notes: [Unchecked] = []
        func note(_ code: String, _ message: String) {
            let line = Unchecked(code: code, message: message)
            if !notes.contains(line) { notes.append(line) }
        }
        let silent = steps.filter { $0.joins == nil }
        if steps.isEmpty {
            var message = "This pattern has several pieces and doesn't say how they go together."
            if pieces.count == 1, let only = pieces.first?.body {
                message = "This pattern makes \(only.title) \(only.make) times and doesn't say whether they are joined."
            }
            findings.append(Found(code: "join.none", message: message, step: nil, join: nil))
        }
        if !silent.isEmpty || steps.isEmpty {
            let what = silent.count < steps.count ? "Some steps don't say what they join, so those seams weren't checked."
                : "How the pieces go together wasn't checked."
            note("join.seams", what + pages(silent))
        }
        var refused = false
        for (i, step) in steps.enumerated() {
            for (j, join) in (step.joins ?? []).enumerated() {
                let title = name(steps, i)
                let places = (join.a + join.b).compactMap { s in bodies[s.piece].map { place(s, $0) } }
                for case let why? in places.map(\.unsaid) { note("join.place", "\(title): \(why).") }
                if let wrong = places.compactMap(\.wrong).first {
                    refused = true
                    findings.append(Found(code: "join.place", message: "\(title): \(wrong).", step: i, join: j))
                    continue
                }
                switch compare(join, bodies) {
                case .fine: break
                case .found(let code, let message): findings.append(Found(code: code, message: "\(title): \(message)", step: i, join: j))
                case .not(let code, let message): note(code, "\(title): \(message)")
                }
            }
        }
        if !steps.isEmpty, silent.isEmpty, refused, several {
            note("join.apart", "Nothing looked for a loose piece, because a join names something that isn't there.")
        } else if !steps.isEmpty, silent.isEmpty, several {
            let joins = steps.flatMap { $0.joins ?? [] }
            if joins.isEmpty {
                findings.append(Found(code: "join.apart", message: "Every step says that it joins no crochet, so nothing holds the pieces together.", step: nil, join: nil))
            } else {
                let left = loose(joins, pieces)
                if !left.isEmpty { findings.append(Found(code: "join.apart", message: "Nothing joins \(list(left)) to the rest.", step: nil, join: nil)) }
            }
        }
        note("join.fit", "Nothing here can tell how the pieces sit once they're sewn.")
        return Report(findings: findings, notChecked: notes)
    }
}
