import Foundation
import Testing
@testable import GraphghanCore

/// fixtures/verify/ (docs/chart-format.md §Verification): charts broken one way each, refused here
/// with the code `tests/test_verify.py` holds the Python reader to.
@Suite struct VerifyFixturesTests {
    struct Expected: Decodable {
        let charts: [String: String]
        let refused: [String: String]
    }

    static let directory = Fixtures.root.appendingPathComponent("fixtures/verify", isDirectory: true)

    static func expected() throws -> Expected {
        try JSONDecoder().decode(Expected.self, from: Data(contentsOf: directory.appendingPathComponent("expected.json")))
    }

    /// The code a chart is refused with, or nil when it opens and has a working order. An error of
    /// any other type has no shared code and fails the test by being thrown.
    static func code(_ data: Data) throws -> String? {
        do { _ = try WorkSequence(chart: Chart.load(data)) } catch let error as ChartError {
            return error.code
        } catch let error as SequenceError {
            return error.code
        }
        return nil
    }

    @Test func everyBrokenChartIsRefusedWithItsCode() throws {
        let charts = try Self.expected().charts
        let files = try FileManager.default.contentsOfDirectory(atPath: Self.directory.path)
            .filter { $0.hasSuffix(".chart.json") }.map { String($0.dropLast(".chart.json".count)) }
        #expect(Set(files) == Set(charts.keys))
        for (name, code) in charts {
            let data = try Data(contentsOf: Self.directory.appendingPathComponent("\(name).chart.json"))
            #expect(try Self.code(data) == code, "\(name)")
        }
    }

    @Test func everyRefusedChartHasItsCode() throws {
        let refused = try Self.expected().refused
        #expect(Set(Fixtures.refusedNames) == Set(refused.keys))
        for (name, code) in refused { #expect(try Self.code(Fixtures.refusedData(name)) == code, "\(name)") }
    }

    /// `NaN` is not JSON, so there is no fixture: the parser refuses the file before any rule runs.
    @Test func aNaNGaugeDoesNotOpen() throws {
        let json = try String(decoding: Fixtures.data("minimal-rows.chart.json"), as: UTF8.self)
        let broken = json.replacingOccurrences(of: "\"stitches\": 14.0", with: "\"stitches\": NaN")
        #expect(broken != json)
        #expect(throws: (any Error).self) { try Chart.load(Data(broken.utf8)) }
    }

    @Test func aWholeNumberFloatIsAFoundationCount() throws {
        let json = try String(decoding: Fixtures.data("minimal-rows.chart.json"), as: UTF8.self)
        let floats = json.replacingOccurrences(of: "\"instructions\": []", with: "\"instructions\": [], \"foundation\": {\"chain\": 15.0, \"first_stitch_in\": 2.0}")
        #expect(try Chart.load(Data(floats.utf8)).foundation?.chain == 15)
        let null = json.replacingOccurrences(of: "\"instructions\": []", with: "\"instructions\": [], \"foundation\": {\"chain\": 15, \"first_stitch_in\": null}")
        #expect(try Chart.load(Data(null.utf8)).foundation?.firstStitchIn == nil)
    }

    @Test func sequenceErrorsHaveCodes() {
        #expect(SequenceError.unsupportedTechnique("tunisian").code == "work.order")
        #expect(SequenceError.malformedPasses("").code == "work.passes")
    }
}
