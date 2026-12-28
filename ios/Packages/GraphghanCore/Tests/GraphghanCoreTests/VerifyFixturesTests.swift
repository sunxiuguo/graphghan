import Foundation
import Testing
@testable import GraphghanCore

/// fixtures/verify/ (docs/chart-format.md §Verification): documents changed one way each, given the
/// codes here that `tests/test_verify.py` holds the Python reader to.
@Suite struct VerifyFixturesTests {
    struct Expected: Decodable {
        let charts: [String: String]
        /// Documents that open, with the codes of everything said about them.
        let opens: [String: [String]]
        let rows: [String: [String]]
        let manifests: [String: [String]]
        let refused: [String: String]
        let refusedRows: [String: String]
        let refusedManifests: [String: String]
    }

    static let directory = Fixtures.root.appendingPathComponent("fixtures/verify", isDirectory: true)

    static func expected() throws -> Expected {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(Expected.self, from: Data(contentsOf: directory.appendingPathComponent("expected.json")))
    }

    /// The code a chart is refused with, or nil when it opens and has a working order. An error of
    /// any other type has no shared code and fails the test by being thrown.
    static func code(_ data: Data) throws -> String? {
        do { _ = try WorkSequence(chart: Chart.load(data)) } catch let error as ChartError {
            return error.code
        } catch let error as SequenceError {
            return error.code
        } catch let error as DecodingError {
            return PatternBundle.code(of: error)
        }
        return nil
    }

    static func data(_ file: String) throws -> Data { try Data(contentsOf: directory.appendingPathComponent(file)) }

    /// The names of the files in a directory that end in `.<suffix>.json`.
    static func names(_ suffix: String, in directory: URL = directory) throws -> Set<String> {
        let ending = ".\(suffix).json"
        return Set(try FileManager.default.contentsOfDirectory(atPath: directory.path)
            .filter { $0.hasSuffix(ending) }.map { String($0.dropLast(ending.count)) })
    }

    @Test func everyFixtureIsExpected() throws {
        let expected = try Self.expected()
        #expect(try Self.names("chart") == Set(expected.charts.keys).union(expected.opens.keys))
        #expect(try Self.names("rows") == Set(expected.rows.keys))
        #expect(try Self.names("pattern") == Set(expected.manifests.keys))
        #expect(try Self.names("rows", in: Fixtures.refusedDirectory) == Set(expected.refusedRows.keys))
        #expect(try Self.names("pattern", in: Fixtures.refusedDirectory) == Set(expected.refusedManifests.keys))
    }

    @Test func everyBrokenChartIsRefusedWithItsCode() throws {
        let charts = try Self.expected().charts
        for (name, code) in charts {
            let data = try Data(contentsOf: Self.directory.appendingPathComponent("\(name).chart.json"))
            #expect(try Self.code(data) == code, "\(name)")
        }
    }

    @Test func everyChartThatOpensHasWhatIsSaidAboutIt() throws {
        for (name, codes) in try Self.expected().opens {
            let data = try Self.data("\(name).chart.json")
            #expect(try Self.code(data) == nil, "\(name)")
            #expect(try Agreement.findings(chart: Chart.load(data)).map(\.code) == codes, "\(name)")
        }
    }

    @Test func everyWrittenRowsDocumentHasItsCodes() throws {
        func codes(_ data: Data) -> [String] {
            do { return Agreement.findings(rows: try RowsDocument.load(data)).map(\.code) } catch { return [(error as? RowsError)?.code ?? "\(error)"] }
        }
        let expected = try Self.expected()
        for (name, wanted) in expected.rows { #expect(codes(try Self.data("\(name).rows.json")) == wanted, "\(name)") }
        for (name, code) in expected.refusedRows {
            let data = try Data(contentsOf: Fixtures.refusedDirectory.appendingPathComponent("\(name).rows.json"))
            #expect(codes(data) == [code], "\(name)")
        }
    }

    /// Each manifest stands in for the one in the committed pieced bundle.
    @Test func everyManifestHasItsCodes() throws {
        func codes(_ manifest: Data) throws -> [String] {
            var entries = try PatternBundleTests.piecedEntries()
            entries[PatternBundle.manifestName] = manifest
            do {
                let bundle = try PatternBundle.read(try ZipBuilder(items: entries.map { ZipBuilder.Item($0.key, $0.value) }).build())
                let joined = Joins.check(manifest: bundle.manifest,
                                         charts: Dictionary(uniqueKeysWithValues: bundle.charts.map { ($0.chart.id, $0.chart) }),
                                         rows: Dictionary(uniqueKeysWithValues: bundle.rows.map { ($0.document.id, $0.document) }))
                return bundle.charts.flatMap { Agreement.findings(entry: $0.entry, chart: $0.chart) + Agreement.findings(chart: $0.chart) }.map(\.code)
                    + joined.findings.map(\.code)
            } catch let error as BundleError {
                return [error.code]
            }
        }
        let expected = try Self.expected()
        for (name, wanted) in expected.manifests { #expect(try codes(Self.data("\(name).pattern.json")) == wanted, "\(name)") }
        for (name, code) in expected.refusedManifests {
            let data = try Data(contentsOf: Fixtures.refusedDirectory.appendingPathComponent("\(name).pattern.json"))
            #expect(try codes(data) == [code], "\(name)")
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
        #expect(SequenceError.passesDoNotCover("").code == "work.cover")
    }
}
