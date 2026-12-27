import Foundation
import Testing
@testable import GraphghanCore

/// fixtures/verify/joins.json: pieces, the steps that join them, and what is said about it.
/// `tests/test_joins.py` runs the same cases for Python.
struct JoinsTests {
    struct Piece: Decodable {
        let id: String
        let title: String
        let make: Int?
        let spans: [[Int]]?
        let entries: [[Int?]]?
        let not_rows: Bool?
        let gauge: Gauge?

        struct Gauge: Decodable {
            let stitches, rows, over: Double
            let unit: String
            init(from decoder: Decoder) throws {
                var c = try decoder.unkeyedContainer()
                stitches = try c.decode(Double.self)
                rows = try c.decode(Double.self)
                over = try c.decode(Double.self)
                unit = try c.decode(String.self)
            }
        }

        var body: JoinBody {
            let shape: JoinBody.Shape = if not_rows == true {
                .unknown(why: JoinBody.notRows)
            } else if let spans {
                .spans(spans.flatMap { Array(repeating: $0[1] ..< $0[2], count: $0[0]) })
            } else {
                .entries((entries ?? []).map { JoinBody.Entry(from: $0[0] ?? 0, to: $0[1], count: $0[2]) })
            }
            let size = gauge.map { g in
                let side = g.over * (g.unit == "in" ? 2.54 : 1)
                return JoinBody.Size(across: side / g.stitches, up: side / g.rows, unit: g.unit)
            }
            return JoinBody(title: title, make: make ?? 1, shape: shape, size: size)
        }
    }

    struct Case: Decodable, CustomTestStringConvertible {
        let name: String
        let pieces: [Piece]
        let assembly: [AssemblyStep]
        let findings: [String]
        let not_checked: [String]
        let `where`: [Int]?
        let pages: String?
        let loose: [String]?
        let says: String?
        let lengths: [Double]?
        var testDescription: String { name }
        var bodies: [(id: String, body: JoinBody)] { pieces.map { ($0.id, $0.body) } }
    }
    struct Shared: Decodable { let cases: [Case] }

    static let cases: [Case] = {
        let url = Fixtures.root.appendingPathComponent("fixtures/verify/joins.json")
        return try! JSONDecoder().decode(Shared.self, from: Data(contentsOf: url)).cases
    }()

    @Test func thereAreCases() { #expect(Self.cases.count >= 50) }

    @Test(arguments: cases) func everySharedCaseComesOutAsWritten(_ c: Case) throws {
        let report = Joins.check(steps: c.assembly, pieces: c.bodies)
        #expect(report.findings.map(\.code) == c.findings)
        #expect(report.notChecked.map(\.code) == c.not_checked)
        if let place = c.where, let first = report.findings.first {
            #expect(first.step == place[0])
            #expect(first.join == place[1])
        }
        if let pages = c.pages { #expect(report.seams?.contains(pages) == true) }
        for title in c.loose ?? [] { #expect(report.findings.last?.message.contains(title) == true) }
        if let says = c.says { #expect(report.findings.first?.message.contains(says) == true) }
        if let lengths = c.lengths, let join = c.assembly.first?.joins?.first {
            let bodies = Dictionary(uniqueKeysWithValues: c.bodies.map { ($0.id, $0.body) })
            let a = try Joins.length(join.a, bodies), b = try Joins.length(join.b, bodies)
            #expect(abs(a - lengths[0]) < 0.001)
            #expect(abs(b - lengths[1]) < 0.001)
        }
    }

    // MARK: a piece as a join sees it

    static func manifest() throws -> PatternManifest {
        try JSONDecoder().decode(PatternManifest.self, from: Fixtures.pieces("pattern.json"))
    }

    static func panel() throws -> Chart { try Chart.load(Fixtures.pieces("charts/final-sc/chart.json")) }

    /// The panel with its working order written out, one pass to each grid row in this order. Its id is no
    /// longer right, which is not what is being asked. Its chain and its written lines are left out: they
    /// are only right for the order the pattern has.
    static func panel(passes order: [Int], perRow: Int = 1) throws -> JoinBody {
        let sequence = try WorkSequence(chart: panel())
        var json = try #require(JSONSerialization.jsonObject(with: Fixtures.pieces("charts/final-sc/chart.json")) as? [String: Any])
        var technique = try #require(json["technique"] as? [String: Any])
        technique["start"] = nil
        if perRow > 1 { technique["passes_per_row"] = perRow }
        json["technique"] = technique
        json["foundation"] = nil
        json["written"] = nil
        json["passes"] = try order.map { y in
            let pass = try #require(sequence.passes.first { $0.gridRow == y })
            return ["label": pass.label, "direction": pass.direction?.rawValue ?? "rtl", "grid_row": y,
                    "runs": pass.runs.map { ["code": $0.code, "count": $0.count, "x0": $0.x0 ?? 0] as [String: Any] }] as [String: Any]
        }
        let document = try ChartDocument.decode(JSONSerialization.data(withJSONObject: json))
        return JoinBody(title: "Panel", chart: try Chart.unchecked(document: document))
    }

    /// `start` only matters to a chart that leaves its order to be worked out.
    @Test func thePassesSayWhichRowIsTheFirst() throws {
        let down = try Self.panel(passes: [0, 1, 2, 3, 4]), up = try Self.panel(passes: [4, 3, 2, 1, 0])
        #expect((1 ... 5).map { down.stitches(row: $0) } == [3, 6, 7, 5, 3])
        #expect((1 ... 5).map { up.stitches(row: $0) } == [3, 5, 7, 6, 3])
        #expect(try Self.panel(passes: [2, 1, 0, 3, 4]).why == JoinBody.noOrder)
        #expect(try Self.panel(passes: [4, 4, 3, 3, 2, 2, 1, 1, 0, 0], perRow: 2).stitches(row: 5) == 3)
        #expect(try Self.panel(passes: [4, 3, 4, 3, 2, 2, 1, 1, 0, 0], perRow: 2).why == JoinBody.noOrder)
    }

    /// A schema 1 pattern is one piece, its default chart, and can still be folded and sewn to itself.
    @Test func aManifestWithoutPiecesMeasuresItsChart() throws {
        var json = try #require(JSONSerialization.jsonObject(with: Fixtures.pieces("pattern.json")) as? [String: Any])
        json["schema"] = 1
        json["pieces"] = nil
        let side: [String: Any] = ["piece": "chart", "edge": "left", "from": 1, "to": 9]
        let step: [String: Any] = ["title": "Fold it", "joins": [["a": [side], "b": [side]]]]
        json["assembly"] = [step]
        let manifest = try JSONDecoder().decode(PatternManifest.self, from: JSONSerialization.data(withJSONObject: json))
        let chart = try Self.panel()
        let report = Joins.check(manifest: manifest, charts: [chart.id: chart], rows: [:])
        #expect(report.findings.map(\.code) == ["join.place"])
    }

    @Test func pagesNobodyChecksDoNoHarm() throws {
        let steps = try JSONDecoder().decode([AssemblyStep].self, from: Data(#"[{"title": "Sew", "pages": [-5, 9223372036854775807]}]"#.utf8))
        let body = JoinBody(title: "Motif", make: 2, shape: .unknown(why: JoinBody.notRead))
        #expect(Joins.check(steps: steps, pieces: [("motif", body)]).seams?.contains("-5 and") == true)
    }

    @Test func rowOneIsTheFirstRowWorked() throws {
        let body = JoinBody(title: "Panel", chart: try Self.panel())
        #expect((1 ... 5).map { body.stitches(row: $0) } == [3, 5, 7, 6, 3])
        #expect(body.rows == 5)
        #expect(body.size != nil)
    }

    @Test func aWrittenPieceInRoundsHasNoSides() throws {
        let piece = try #require(Self.manifest().pieces?[1])
        func body(_ label: String) -> JoinBody {
            let entry = RowsDocument.Entry(label: label, from: 1, to: 4, text: "6 sc", count: 6, code: nil, repeatText: nil)
            return JoinBody(piece: piece, rows: RowsDocument(id: "", title: "", palette: [], entries: [entry], pages: [], notes: []))
        }
        for label in ["Rnd 1", "Round 1:", "rnds 2-4"] { #expect(body(label).why == JoinBody.notRows, "\(label)") }
        #expect(body("Roundel row 1").why == nil)
        #expect(body("R 1").rows == 4)
    }

    @Test func aPieceWhoseFileIsNotHereIsNotBlamed() throws {
        let report = Joins.check(manifest: try Self.manifest(), charts: [:], rows: [:])
        #expect(report.findings.isEmpty)
        #expect(report.seams == "How the pieces go together wasn't checked. The pattern shows it on pages 3 to 5.")
    }

    // MARK: the documents

    @Test func aRowsDocumentWithAGaugeKeepsItsID() throws {
        let url = VerifyFixturesTests.directory.appendingPathComponent("rows-gauge.rows.json")
        let with = try RowsDocument.load(Data(contentsOf: url))
        let without = try RowsDocument.load(Fixtures.pieces("pieces/strip.rows.json"))
        #expect(with.id == without.id)
        #expect(with.gauge?.rows == 16)
        #expect(without.gauge == nil)
    }

    /// Labels and gauge are in no id, so two pieces can share one. Here the strip is worked in rounds, the
    /// fin has the same words in rows, and each is measured as its own file says.
    @Test func twoPiecesWithOneIDKeepTheirOwnFiles() throws {
        var entries = try PatternBundleTests.piecedEntries()
        let strip = try Fixtures.pieces("pieces/strip.rows.json")
        let rounds = try #require(String(data: strip, encoding: .utf8)).replacingOccurrences(of: "\"label\": \"R ", with: "\"label\": \"Rnd ")
        entries["pieces/strip.rows.json"] = Data(rounds.utf8)
        entries["pieces/fin.rows.json"] = strip
        var json = try #require(JSONSerialization.jsonObject(with: Fixtures.pieces("pattern.json")) as? [String: Any])
        var pieces = try #require(json["pieces"] as? [[String: Any]])
        let (a, b) = (try #require(pieces.firstIndex { $0["id"] as? String == "strip" }), try #require(pieces.firstIndex { $0["id"] as? String == "fin" }))
        pieces[b]["rows_id"] = pieces[a]["rows_id"]
        json["pieces"] = pieces
        let join: [String: Any] = ["a": [["piece": "fin", "edge": "left", "from": 1, "to": 9]], "b": [["piece": "panel", "edge": "left"]]]
        json["assembly"] = [["title": "Sew the fin on", "joins": [join]]]
        entries[PatternBundle.manifestName] = try JSONSerialization.data(withJSONObject: json)
        let data = try ZipBuilder(items: entries.map { ZipBuilder.Item($0.key, $0.value) }).build()
        #expect(throws: BundleError.badJoin("Sew the fin on: it names row 9, but Fin has 5 rows.")) { try PatternBundle.read(data) }
    }

    @Test func aMisplacedJoinSaysWhichStepAndWhy() throws {
        var entries = try PatternBundleTests.piecedEntries()
        entries[PatternBundle.manifestName] = try VerifyFixturesTests.data("joins-a-row-too-far.pattern.json")
        let data = try ZipBuilder(items: entries.map { ZipBuilder.Item($0.key, $0.value) }).build()
        let why = "Sew the strip round the panel: it names row 6, but Panel has 5 rows."
        #expect(throws: BundleError.badJoin(why)) { try PatternBundle.read(data) }
        #expect(BundleError.badJoin(why).message == "This pattern's assembly can't be followed. \(why)")
    }
}
