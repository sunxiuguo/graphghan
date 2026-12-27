import Foundation
import Testing
@testable import GraphghanCore

/// `fixtures/verify/` pins the codes (`VerifyFixturesTests`); this suite pins how a line is read, what
/// a good pattern gives, and the sentences the app shows.
@Suite struct AgreementTests {
    struct Line: Sendable { let text: String; let number: [Int]?; let total: Int?; let word: String? }

    /// `tests/test_agreement.py` reads the same lines the same way.
    static let lines = [
        Line(text: "Row 1 (RS): 189 Y (189 sts)", number: [1, 1], total: 189, word: "sts"),
        Line(text: "R 57 [←]: 9 sc, (White) 15 sc, 1 dec [25]", number: [57, 57], total: 25, word: ""),
        Line(text: "R 2 - R 26: ch 1, turn, 6 sc [6].", number: [2, 26], total: 6, word: ""),
        Line(text: "Rounds 3–5: 12 sc (12 Stitches)", number: [3, 5], total: 12, word: "stitches"),
        Line(text: "Row 6 [WS]: (White) x 4 (52 squares)", number: [6, 6], total: 52, word: "squares"),
        Line(text: "Rows 5, 7 and 9: 3 sc", number: nil, total: nil, word: nil),
        Line(text: "Row 3 8 white, (2 sc, inc) x 3", number: nil, total: nil, word: nil),
        Line(text: "ch 1, turn, 6 sc [6]. Check the alignment.", number: nil, total: nil, word: nil),
        Line(text: "dc in row 4: 3 sc (3 dc)", number: nil, total: nil, word: nil),
        Line(text: "Row 4: (inc, 1 sc) x (3)", number: [4, 4], total: nil, word: nil),
        Line(text: "Row 4: *sc, inc* (18)", number: [4, 4], total: 18, word: ""),
        Line(text: "Row 4: 1 black, 3 box (4)", number: [4, 4], total: 4, word: ""),
        Line(text: "(6)" + String(repeating: " ", count: 20_000) + "x", number: nil, total: nil, word: nil),
        Line(text: "", number: nil, total: nil, word: nil),
    ]

    @Test(arguments: lines) func readingALine(line: Line) {
        #expect(Agreement.rowNumber(line.text).map { [$0.first, $0.last] } == line.number)
        #expect(Agreement.printedTotal(line.text)?.count == line.total)
        #expect(Agreement.printedTotal(line.text)?.word == line.word)
    }

    /// The entries that are asked about, in a document of `(from, to, label)` entries of 6 stitches.
    static func asked(_ entries: [(Int, Int?, String)]) throws -> [String] {
        let rows = entries.map { RowsDocument.Entry(label: "R \($0.0)", from: $0.0, to: $0.1, text: "\($0.2): 6 sc", count: nil, code: nil, repeatText: nil) }
        let document = RowsDocument(id: "", title: "", palette: [], entries: rows, pages: [], notes: [])
        return Agreement.findings(rows: document).map(\.message)
    }

    /// `tests/test_agreement.py` has the same lists.
    @Test func aPatternKeepsItsOwnNumbering() throws {
        #expect(try Self.asked([(1, 1, "R 2"), (2, 26, "R 3 - R 27"), (27, 27, "R 28")]).isEmpty)
        #expect(try Self.asked([(1, 1, "R 1"), (2, 20, "R 2 - R 26"), (21, 26, "R 2 - R 26")]).isEmpty)
        #expect(try Self.asked([(1, 1, "R 1"), (2, 26, "R 2 - R 20"), (27, 27, "R 27")]) == ["The words for R 2 are labelled R 2 - R 20."])
        #expect(try Self.asked([(1, 1, "R 1"), (2, nil, "R 2")]).isEmpty)
        #expect(try Self.asked((0 ..< 30).map { ($0 + 1, $0 + 1, "Row \($0 % 10 + 1)") }).isEmpty)
        #expect(try Self.asked([(1, 1, "Row 1"), (2, 2, "Row 2"), (3, 3, "Row 3"), (4, 4, "Rnd 1")]).isEmpty)
        #expect(try Self.asked([(1, 1, "Row 3"), (2, 2, "Row 2"), (3, 3, "Row 1")]).count == 2)
    }

    /// `tests/test_agreement.py` has the same document: one offset at a time it is ten billion
    /// comparisons.
    @Test(.timeLimit(.minutes(1))) func numberingIsLookedForOnceNotOnceARow() throws {
        #expect(try Self.asked((1 ... 100_000).map { ($0, $0, "Row 1") }).count == 99_999)
    }

    @Test func goodChartsAgreeWithThemselves() throws {
        for name in Fixtures.chartNames {
            let chart = try Chart.load(Fixtures.data("\(name).chart.json"))
            #expect(Agreement.findings(chart: chart).isEmpty, "\(name)")
        }
    }

    static func sentences(_ bundle: PatternBundle) -> [String] {
        Agreement.sentences(manifest: bundle.manifest,
                            charts: Dictionary(bundle.charts.map { ($0.chart.id, $0.chart) }, uniquingKeysWith: { a, _ in a }),
                            rows: Dictionary(bundle.rows.map { ($0.document.id, $0.document) }, uniquingKeysWith: { a, _ in a }))
    }

    @Test(arguments: ["craigh-na-dun", "pieces-basic"]) func goodBundlesHaveNothingToSay(name: String) throws {
        #expect(try Self.sentences(PatternBundle.read(Fixtures.bundle(name))).isEmpty)
    }

    @Test func aSentenceNamesThePieceTheRowAndBothSides() throws {
        var entries = try PatternBundleTests.piecedEntries()
        entries[PatternBundle.manifestName] = try VerifyFixturesTests.data("manifest-stitches.pattern.json")
        let bundle = try PatternBundle.read(try ZipBuilder(items: entries.map { ZipBuilder.Item($0.key, $0.value) }).build())
        #expect(Self.sentences(bundle) == ["Panel: The pattern lists \(2400.formatted()) stitches for this chart, but it has 24."])

        let total = try Chart.load(VerifyFixturesTests.data("written-total.chart.json"))
        #expect(Agreement.findings(chart: total).map(\.message)
            == ["Row 2's words end with a total of 9, but the chart has 5 stitches there."])
        let reversed = try Chart.load(VerifyFixturesTests.data("written-reversed.chart.json"))
        #expect(Agreement.findings(chart: reversed).first?.message == "The words for Row 1 are labelled R 5.")
    }

    /// Two passes over a row carry its one number, and each works the whole row.
    @Test func aTunisianRowIsTwoPasses() throws {
        let chart = try Chart.load(Fixtures.data("tunisian-passes.chart.json"))
        #expect(chart.passesPerRow == 2)
        #expect(try WorkSequence(chart: chart).passes.map(\.label) == ["Row 1 forward", "Row 1 return", "Row 2 forward", "Row 2 return"])
        #expect(chart.document.stats == nil && chart.id.hasPrefix("sha256:"))
    }
}
