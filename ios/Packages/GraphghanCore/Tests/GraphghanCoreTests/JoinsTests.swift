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

    @Test func rowOneIsTheFirstRowWorked() throws {
        let piece = try #require(Self.manifest().pieces?.first)
        let data = try Fixtures.pieces("charts/final-sc/chart.json")
        let chart = try Chart.load(data)
        let body = JoinBody(piece: piece, chart: chart)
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

    @Test func aMisplacedJoinSaysWhichStepAndWhy() throws {
        var entries = try PatternBundleTests.piecedEntries()
        entries[PatternBundle.manifestName] = try VerifyFixturesTests.data("joins-a-row-too-far.pattern.json")
        let data = try ZipBuilder(items: entries.map { ZipBuilder.Item($0.key, $0.value) }).build()
        let why = "Sew the strip round the panel: it names row 6, but Panel has 5 rows."
        #expect(throws: BundleError.badJoin(why)) { try PatternBundle.read(data) }
        #expect(BundleError.badJoin(why).message == "This pattern's assembly can't be followed. \(why)")
    }
}
