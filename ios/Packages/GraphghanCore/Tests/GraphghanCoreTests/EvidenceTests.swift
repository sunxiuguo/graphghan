import Foundation
import Testing
@testable import GraphghanCore

/// fixtures/verify/evidence.json: a picture, its written rows, and what comparing them says.
/// `tests/test_evidence.py` runs the same cases for Python.
struct EvidenceTests {
    struct Case: Decodable, CustomTestStringConvertible {
        struct Row: Decodable {
            struct Run: Decodable {
                let code: String
                let count: Int
                init(from decoder: Decoder) throws {
                    var pair = try decoder.unkeyedContainer()
                    code = try pair.decode(String.self)
                    count = try pair.decode(Int.self)
                }
            }
            let row: Int
            let runs: [Run]
            let total: Int?
        }
        struct Said: Decodable, Equatable {
            struct Where: Decodable, Equatable {
                let row: Int?
                let corner: String?
                let every_row: String?
            }
            let code: String
            let `where`: Where
        }
        let name: String
        let picture: [[UInt8]]
        let codes: [String]
        let row1: String
        let rows: [Row]
        let ground: UInt8?
        let unread: Int?
        let findings: [Said]
        let compared: [Int]
        let pairing: [String: Int]
        let shaped: Bool
        var testDescription: String { name }
    }
    struct Shared: Decodable { let cases: [Case] }

    static let cases: [Case] = {
        let url = Fixtures.root.appendingPathComponent("fixtures/verify/evidence.json")
        return try! JSONDecoder().decode(Shared.self, from: Data(contentsOf: url)).cases
    }()

    @Test(arguments: cases) func everySharedCaseComesOutAsWritten(_ c: Case) {
        let rows = c.rows.map { r in RowsChart.Row(row: r.row, runs: r.runs.map { ($0.code, $0.count) }, total: r.total) }
        let found = Evidence.compare(grid: c.picture.flatMap { $0 }, width: c.picture[0].count, height: c.picture.count, rows: rows,
                                     codes: c.codes, colours: [], row1: c.row1, ground: c.ground, unread: c.unread ?? 0)
        let said = found.findings.map { Case.Said(code: $0.code, where: .init(row: $0.row, corner: $0.corner, every_row: $0.everyRow)) }
        #expect(said == c.findings)
        #expect(found.compared == c.compared)
        #expect(found.pairing == Dictionary(uniqueKeysWithValues: c.pairing.map { (Int($0.key)!, $0.value) }))
        #expect((found.ground != nil) == c.shaped)
    }

    @Test func thereAreCases() { #expect(Self.cases.count >= 30) }

    @Test func aQuestionShowsTheRowBothWays() {
        let grid: [UInt8] = [1, 1, 0, 0, 0, 0, 1, 1]
        let rows = [RowsChart.Row(row: 1, runs: [("W", 2), ("K", 2)], total: nil), RowsChart.Row(row: 2, runs: [("W", 1), ("K", 3)], total: nil)]
        let found = Evidence.compare(grid: grid, width: 4, height: 2, rows: rows, codes: ["K", "W"], colours: [])
        #expect(found.findings.map(\.message) == ["Row 2 is drawn as 2 W, 2 K and written as 1 W, 3 K."])
    }
}
