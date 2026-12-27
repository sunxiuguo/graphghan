import Foundation
import Testing
@testable import GraphghanCore

/// A row that differs, as it is put to the maker, and what each answer does to the chart (#264).
struct RowQuestionsTests {
    typealias Row = RowsChart.Row

    //   row 4   . . A A A . .
    //   row 3   . A B B A A .      (0 is the background, 1 is A, 2 is B)
    //   row 2   . A A B B A .
    //   row 1   . . A A A . .      row 1 starts bottom right, so odd rows are written right to left
    static let grid = RowsChartTests.shapedGrid
    static let palette = [ChartDraft.Palette(code: "A", name: "Light blue", hex: "#a0c0e0", use: ChartDraft.Palette.noStitch),
                          ChartDraft.Palette(code: "B", name: "Black", hex: "#101010"), ChartDraft.Palette(code: "C", name: "White", hex: "#f0f0f0")]
    static let draft = ChartDraft(pattern: .init(id: "x", title: "X", version: "0.1.0"), palette: palette,
                                  rows: ["2A3B2A", "1A1B2C2B1A", "1A2B2C1B1A", "2A3B2A"], width: 7, height: 4, gauge: .init())

    /// The key's codes are not the chart's: K is black, W is white.
    static func rows(_ row: Int = 0, _ runs: [(code: String, count: Int)] = []) -> [Row] {
        let right: [[(code: String, count: Int)]] = [[("K", 3)], [("K", 2), ("W", 2), ("K", 1)], [("K", 2), ("W", 2), ("K", 1)], [("K", 3)]]
        return (1...4).map { Row(row: $0, runs: $0 == row ? runs : right[$0 - 1], total: nil) }
    }

    static func questions(_ rows: [Row]) -> ChartQuestions {
        let found = Evidence.compare(grid: grid, width: 7, height: 4, rows: rows, codes: ["K", "W"], colours: palette.map(\.name), ground: 0)
        return ChartQuestions(found, grid: grid, width: 7, height: 4, palette: palette, written: rows, codes: ["K", "W"])
    }

    static let record = ImportRecord(grid: true, check: .finished, rowsChecked: 4, rowsTotal: 4, rowsDisagree: [3], gaugePrinted: false, problem: nil)

    @Test func rowsThatAgreeAskNothing() { #expect(Self.questions(Self.rows()).isEmpty) }

    @Test func aRowIsShownBothWaysInTheChartsColours() throws {
        let q = try #require(Self.questions(Self.rows(3, [("K", 1), ("W", 3), ("K", 1)])).rows.first)
        #expect(q.row == 3 && q.line == 1 && q.why == nil)
        #expect(q.drawn == [.init(colour: 1, code: "B", count: 2), .init(colour: 2, code: "C", count: 2), .init(colour: 1, code: "B", count: 1)])
        #expect(q.written == [.init(colour: 1, code: "K", count: 1), .init(colour: 2, code: "W", count: 3), .init(colour: 1, code: "K", count: 1)])
        // On its stitches, and the background beside them left alone.
        #expect(q.asWritten == "1A1B3C1B1A")
    }

    /// Row 3 is written right to left and row 2 left to right.
    @Test func aRowTakenAsWrittenGoesInTheWayItIsWorked() throws {
        let odd = Self.questions(Self.rows(3, [("W", 1), ("K", 4)])).apply([3: .written], to: Self.draft, record: Self.record)
        #expect(odd.draft.rows == ["2A3B2A", "1A4B1C1A", "1A2B2C1B1A", "2A3B2A"] && odd.record.rowsAnswered == [3])
        let even = Self.questions(Self.rows(2, [("W", 1), ("K", 4)])).apply([2: .written], to: Self.draft, record: Self.record)
        #expect(even.draft.rows == ["2A3B2A", "1A1B2C2B1A", "1A1C4B1A", "2A3B2A"])
    }

    @Test func aRowKeptAsDrawnIsSettledAndChangesNothing() {
        let kept = Self.questions(Self.rows(3, [("W", 1), ("K", 4)])).apply([3: .drawn], to: Self.draft, record: Self.record)
        #expect(kept.draft == Self.draft && kept.record.rowsAnswered == [3] && kept.record.openRows.isEmpty)
    }

    @Test func noAnswerLeavesTheSameBytes() {
        let none = Self.questions(Self.rows(3, [("W", 1), ("K", 4)])).apply([:], to: Self.draft, record: Self.record)
        #expect(ChartWriter.encode(none.draft).data == ChartWriter.encode(Self.draft).data && none.record == Self.record)
    }

    @Test func aRowThatDoesNotFitCannotBeTakenAsWritten() throws {
        let asked = Self.questions(Self.rows(2, [("K", 40)]))
        let q = try #require(asked.rows.first)
        #expect(asked.rows.count == 1 && q.asWritten == nil && q.why == "It is written as 40 stitches, and the chart has 5 there.")
        let forced = asked.apply([2: .written], to: Self.draft, record: Self.record)
        #expect(forced.draft == Self.draft && forced.record.rowsAnswered.isEmpty)
    }

    /// A bordered blanket whose border GridChart marked "no stitch", with rows that name the border: a
    /// written row that puts the border inside the motif would make a chart that does not open.
    @Test func aRowThatWouldBreakTheBackgroundCannotBeTaken() throws {
        let rows = [Row(row: 1, runs: [("L", 2), ("K", 3), ("L", 2)], total: nil), Row(row: 2, runs: [("L", 1), ("K", 2), ("W", 2), ("K", 1), ("L", 1)], total: nil),
                    Row(row: 3, runs: [("L", 1), ("K", 2), ("L", 2), ("K", 1), ("L", 1)], total: nil), Row(row: 4, runs: [("L", 2), ("K", 3), ("L", 2)], total: nil)]
        let codes = ["L", "K", "W"]
        let found = Evidence.compare(grid: Self.grid, width: 7, height: 4, rows: rows, codes: codes, colours: [], ground: 0)
        let asked = ChartQuestions(found, grid: Self.grid, width: 7, height: 4, palette: Self.palette, written: rows, codes: codes)
        #expect(asked.rows.map(\.row) == [3] && asked.rows[0].asWritten == nil)
        #expect(asked.rows[0].why == "It puts light blue among the stitches, and the chart keeps that colour for its background.")
    }

    @Test func aRowTakenAsWrittenIsAChartThatOpens() throws {
        let taken = Self.questions(Self.rows(3, [("W", 1), ("K", 4)])).apply([3: .written], to: Self.draft, record: Self.record)
        #expect(try Chart.load(ChartWriter.encode(taken.draft).data).height == 4)
    }

    /// A written row the picture does not have can still be settled: there is nothing to draw for it.
    @Test func aRowPastThePictureCanBeKeptAsDrawn() throws {
        let asked = Self.questions(Self.rows().filter { $0.row != 4 } + [Row(row: 40, runs: [("K", 3)], total: nil)])
        #expect(asked.rows.map(\.row) == [4, 40] && asked.rows[1].drawn.isEmpty && asked.rows[1].asWritten == nil)
        let kept = asked.apply([40: .drawn], to: Self.draft, record: Self.record)
        #expect(kept.draft == Self.draft && kept.record.rowsAnswered == [40])
    }

    @Test func aRowWrittenTwiceOrInAnotherColourSaysWhy() throws {
        let twice = Self.rows() + [Row(row: 2, runs: [("K", 5)], total: nil)]
        #expect(try #require(Self.questions(twice).rows.first).why == "Row 2 is written 2 times.")
        #expect(try #require(Self.questions(Self.rows(2, [("Q", 5)])).rows.first).why == "It uses Q, which isn't one of this chart's colours.")
    }
}
