import SwiftUI
import Testing
import GraphghanCore
@testable import Graphghan

@MainActor
@Suite struct PatternDetailTests {
    @Test func content() throws {
        let manifest = TestManifest.make(chartID: "final-sc")
        let chart = try Chart.load(TestFixtures.data("two-letter-codes.chart.json"))
        let view = PatternDetailContent(manifest: manifest, chart: chart, preview: nil, onStart: {}, onBrowse: { _ in })
            .background(Color.ground.weave())
        #expect(try Snapshots.assert(view, named: "pattern-detail", size: CGSize(width: 390, height: 760)))
    }

    @Test func contentWithThingsToCheck() throws {
        let manifest = TestManifest.make(chartID: "final-sc")
        let chart = try Chart.load(TestFixtures.data("two-letter-codes.chart.json"))
        let sentences = [
            "Row 2's words end with a total of 9, but the chart has 12 stitches there.",
            "The pattern lists 240 stitches for this chart, but it has 24.",
        ]
        let view = PatternDetailContent(manifest: manifest, chart: chart, preview: nil, worthChecking: sentences, onStart: {}, onBrowse: { _ in })
            .background(Color.ground.weave())
        #expect(try Snapshots.assert(view, named: "pattern-detail-worth-checking", size: CGSize(width: 390, height: 920)))
    }

    @Test func aLongListOfThingsToCheckStaysShort() {
        let sentences = (1...184).map { "Sentence \($0)." }
        #expect(PatternDetailContent.worthCheckingLines([]).shown.isEmpty)
        let five = PatternDetailContent.worthCheckingLines(Array(sentences.prefix(5)))
        #expect(five.shown.count == 5 && five.more == nil)
        let long = PatternDetailContent.worthCheckingLines(sentences)
        #expect(long.shown == Array(sentences.prefix(5)))
        #expect(long.more == "And 179 more like these.")
    }
}
