import Testing
@testable import GraphghanCore

@Suite struct WorkEngineTests {
    // 12 passes (rows, so every pass but the last has a boundary step); rows 1,2,11,12 have one run of 14;
    // rows 3-10 have 2A 10B 2A. No run reaches 20, so with one tap per run nothing counts; the
    // default ten splits the 14s (#279).
    static let seq = try! WorkSequence(chart: Chart.load(Fixtures.data("minimal-rows.chart.json")))
    // Craigh na Dun row 42 (ltr): run 10 is 117 C, a fill.
    static let craigh = try! WorkSequence(chart: Chart.load(Fixtures.data("craigh-na-dun.chart.json")))
    static let fill = Cursor(row: 42, run: 10)

    @Test func advanceWithinRow() {
        let step = WorkEngine.apply(.advance, to: Cursor(row: 3, run: 0), in: Self.seq)
        #expect(step == WorkStep(cursor: Cursor(row: 3, run: 1), kind: .advance, startedNewRow: false, finished: false))
    }

    @Test func advanceReachesTheBoundaryThenTheNextRow() {
        let toBoundary = WorkEngine.apply(.advance, to: Cursor(row: 3, run: 2), in: Self.seq)
        #expect(toBoundary == WorkStep(cursor: Cursor(row: 3, run: 3), kind: .advance, startedNewRow: false, finished: false, atBoundary: true))
        let turned = WorkEngine.apply(.advance, to: Cursor(row: 3, run: 3), in: Self.seq)
        #expect(turned == WorkStep(cursor: Cursor(row: 4, run: 0), kind: .advance, startedNewRow: true, finished: false, runsWalked: 0))
        #expect(WorkEngine.apply(.advance, to: .start, in: Self.seq, step: .wholeRun)?.cursor == Cursor(row: 1, run: 1))
        #expect(WorkEngine.apply(.advance, to: .start, in: Self.seq)?.cursor == Cursor(row: 1, run: 0, stitch: 10))   // the default ten, of 14
    }

    @Test func roundsHaveNoBoundaryStep() throws {
        let rounds = try WorkSequence(chart: Chart.load(Fixtures.data("minimal-rounds.chart.json")))
        let last = rounds.passes[0].runs.count - 1
        #expect(WorkEngine.apply(.advance, to: Cursor(row: 1, run: last), in: rounds, step: .wholeRun)?.cursor == Cursor(row: 2, run: 0))
    }

    @Test func advanceAtTheEndFinishes() {
        let last = Cursor(row: 12, run: 0)
        let step = WorkEngine.apply(.advance, to: last, in: Self.seq, step: .wholeRun)
        #expect(step == WorkStep(cursor: Cursor(row: 12, run: 1), kind: .advance, startedNewRow: false, finished: true))
        #expect(WorkEngine.isFinished(Cursor(row: 12, run: 1), in: Self.seq))
        #expect(WorkEngine.apply(.advance, to: Cursor(row: 12, run: 1), in: Self.seq) == nil)
    }

    @Test func backWithinAndAcrossRows() {
        #expect(WorkEngine.apply(.back, to: Cursor(row: 3, run: 2), in: Self.seq)?.cursor == Cursor(row: 3, run: 1))
        // from a row's first run, Back returns to the previous row's boundary position
        let step = WorkEngine.apply(.back, to: Cursor(row: 4, run: 0), in: Self.seq)
        #expect(step == WorkStep(cursor: Cursor(row: 3, run: 3), kind: .back, startedNewRow: false, finished: false, atBoundary: true, runsWalked: 0))
        // and from the boundary to the row's last run
        #expect(WorkEngine.apply(.back, to: Cursor(row: 3, run: 3), in: Self.seq)?.cursor == Cursor(row: 3, run: 2))
        #expect(WorkEngine.apply(.back, to: Cursor(row: 12, run: 1), in: Self.seq, step: .wholeRun)?.cursor == Cursor(row: 12, run: 0))
    }

    @Test func backAtTheStartIsNoOp() {
        #expect(WorkEngine.apply(.back, to: .start, in: Self.seq) == nil)
    }

    @Test func jump() {
        #expect(WorkEngine.apply(.jump(row: 7), to: .start, in: Self.seq) == WorkStep(cursor: Cursor(row: 7, run: 0), kind: .jump, startedNewRow: true, finished: false, runsWalked: 0))
        #expect(WorkEngine.apply(.jump(row: 0), to: .start, in: Self.seq) == nil)
        #expect(WorkEngine.apply(.jump(row: 13), to: .start, in: Self.seq) == nil)
        #expect(WorkEngine.apply(.jump(row: 3, run: 2), to: Cursor(row: 3, run: 0), in: Self.seq)
            == WorkStep(cursor: Cursor(row: 3, run: 2), kind: .jump, startedNewRow: false, finished: false, runsWalked: 0))
        #expect(WorkEngine.apply(.jump(row: 3, run: 3), to: .start, in: Self.seq) == nil)  // the boundary is reached only by advancing
        // a stitch offset in a run the step covers rounds down to its start
        #expect(WorkEngine.apply(.jump(row: 3, run: 1, stitch: 4), to: .start, in: Self.seq)?.cursor == Cursor(row: 3, run: 1))
    }

    @Test func fillCountsByTheStep() {
        #expect(WorkEngine.isCounting(Self.fill, in: Self.craigh))
        #expect(!WorkEngine.isCounting(Cursor(row: 42, run: 8), in: Self.craigh))
        let ten = WorkEngine.apply(.advance, to: Self.fill, in: Self.craigh, step: .ten)
        #expect(ten?.cursor == Cursor(row: 42, run: 10, stitch: 10) && ten?.startedNewRow == false)
        #expect(WorkEngine.apply(.advance, to: Cursor(row: 42, run: 10, stitch: 110), in: Self.craigh, step: .ten)?.cursor == Cursor(row: 42, run: 11))  // 120 ≥ 117
        #expect(WorkEngine.apply(.advance, to: Self.fill, in: Self.craigh, step: .wholeRun)?.cursor == Cursor(row: 42, run: 11))
        #expect(WorkEngine.apply(.advance, to: Self.fill, in: Self.craigh, step: .one)?.cursor == Cursor(row: 42, run: 10, stitch: 1))
    }

    @Test(arguments: CountStep.allCases) func advanceAndBackAreInversesAlongAFill(_ step: CountStep) {
        var forward: [Cursor] = [Self.fill]
        while let s = WorkEngine.apply(.advance, to: forward.last!, in: Self.craigh, step: step), s.cursor.run == 10 { forward.append(s.cursor) }
        let afterFill = WorkEngine.apply(.advance, to: forward.last!, in: Self.craigh, step: step)!.cursor
        #expect(afterFill == Cursor(row: 42, run: 11))
        var back = afterFill
        for expected in forward.reversed() {
            back = WorkEngine.apply(.back, to: back, in: Self.craigh, step: step)!.cursor
            #expect(back == expected)
        }
        #expect(WorkEngine.stride(step, for: Self.craigh.pass(at: 42)!.runs[10]) == (step == .wholeRun ? 117 : step.rawValue))
    }

    /// #140: what the button shows is what the tap counts, all the way to the fill's last stitch.
    @Test(arguments: CountStep.allCases) func tapCountIsWhatEachTapCounts(_ step: CountStep) {
        let run = Self.craigh.pass(at: 42)!.runs[10]
        var cursor = Self.fill
        var counted = 0
        while cursor.run == 10 {
            let tap = WorkEngine.tapCount(step, from: cursor.stitch, in: run)
            counted += tap
            cursor = WorkEngine.apply(.advance, to: cursor, in: Self.craigh, step: step)!.cursor
            #expect(cursor == (counted < run.count ? Cursor(row: 42, run: 10, stitch: counted) : Cursor(row: 42, run: 11)))
        }
        #expect(counted == 117)
        // a step chosen part-way through a fill counts from where the cursor is
        #expect(WorkEngine.tapCount(.twenty, from: 110, in: run) == 7 && WorkEngine.tapCount(.twenty, from: 95, in: run) == 20)
    }

    @Test func backIntoAFillLandsOnItsLastStep() {
        #expect(WorkEngine.apply(.back, to: Cursor(row: 42, run: 11), in: Self.craigh, step: .ten)?.cursor == Cursor(row: 42, run: 10, stitch: 110))
        #expect(WorkEngine.apply(.back, to: Cursor(row: 42, run: 11), in: Self.craigh, step: .wholeRun)?.cursor == Cursor(row: 42, run: 10))
        #expect(WorkEngine.apply(.back, to: Cursor(row: 42, run: 11), in: Self.craigh, step: .one)?.cursor == Cursor(row: 42, run: 10, stitch: 116))
        #expect(WorkEngine.apply(.back, to: Cursor(row: 42, run: 10, stitch: 10), in: Self.craigh, step: .ten)?.cursor == Self.fill)
    }

    @Test func jumpIntoAFillRoundsDownToTheStep() {
        #expect(WorkEngine.apply(.jump(row: 42, run: 10, stitch: 47), to: .start, in: Self.craigh, step: .ten)?.cursor == Cursor(row: 42, run: 10, stitch: 40))
        #expect(WorkEngine.apply(.jump(row: 42, run: 10, stitch: 47), to: .start, in: Self.craigh, step: .wholeRun)?.cursor == Self.fill)
        #expect(WorkEngine.apply(.jump(row: 42, run: 10, stitch: 117), to: .start, in: Self.craigh) == nil)
    }

    // MARK: the step in runs too short to be a fill (#279)

    // Craigh na Dun Row 5 (rtl): 4Y 8G 2Y 2G, then `3Y 4G` x22. Run 1 is the tester's run.
    static let eight = Cursor(row: 5, run: 1)

    @Test func aShortRunCountsByAStepSmallerThanIt() {
        #expect(Self.craigh.pass(at: 5)!.runs[1].count == 8)
        #expect(WorkEngine.isCounting(Self.eight, in: Self.craigh, step: .five))
        let first = WorkEngine.apply(.advance, to: Self.eight, in: Self.craigh, step: .five)
        #expect(first == WorkStep(cursor: Cursor(row: 5, run: 1, stitch: 5), kind: .advance, startedNewRow: false, finished: false, runsWalked: 0))
        #expect(WorkEngine.apply(.advance, to: first!.cursor, in: Self.craigh, step: .five)?.cursor == Cursor(row: 5, run: 2))
    }

    /// One tap finishes a run the step already covers, so nothing counts there.
    @Test func aRunTheStepCoversIsOneTap() {
        for step in [CountStep.ten, .twenty, .wholeRun] {
            #expect(!WorkEngine.isCounting(Self.eight, in: Self.craigh, step: step))
            #expect(WorkEngine.apply(.advance, to: Self.eight, in: Self.craigh, step: step)?.cursor == Cursor(row: 5, run: 2))
        }
        #expect(!WorkEngine.isCounting(Cursor(row: 5, run: 0), in: Self.craigh, step: .five))   // 4 Y
    }

    @Test func everyStitchCountsInTheBorderBraidToo() {
        #expect(WorkEngine.apply(.advance, to: Cursor(row: 42, run: 2), in: Self.craigh, step: .one)?.cursor == Cursor(row: 42, run: 2, stitch: 1))
    }

    /// A repeat's tap has its own setting (#81), so the step never splits it.
    @Test(arguments: CountStep.allCases) func aRepeatIsNeverCountedByTheStep(_ step: CountStep) {
        let start = Cursor(row: 179, run: 8)   // 5Y 2G x22
        #expect(!WorkEngine.isCounting(start, in: Self.craigh, step: step))
        #expect(WorkEngine.apply(.advance, to: start, in: Self.craigh, step: step)?.cursor == Cursor(row: 179, run: 10))
        #expect(WorkEngine.apply(.advance, to: start, in: Self.craigh, step: step, perRepetition: false)?.cursor == Cursor(row: 179, run: 9))
        #expect(WorkEngine.apply(.jump(row: 179, run: 8, stitch: 3), to: .start, in: Self.craigh, step: step)?.cursor == start)
    }

    /// A larger step chosen part-way through a short run finishes it from where the cursor is.
    @Test func aLargerStepChosenPartWayFinishesTheRun() {
        let five = Cursor(row: 5, run: 1, stitch: 5)
        for step in [CountStep.ten, .wholeRun] {
            #expect(WorkEngine.isCounting(five, in: Self.craigh, step: step))
            #expect(WorkEngine.apply(.advance, to: five, in: Self.craigh, step: step)?.cursor == Cursor(row: 5, run: 2))
            #expect(WorkEngine.apply(.back, to: five, in: Self.craigh, step: step)?.cursor == Self.eight)
        }
    }

    @Test func jumpIntoAShortRunRoundsDownToTheStep() {
        func landed(_ step: CountStep) -> Cursor? { WorkEngine.apply(.jump(row: 5, run: 1, stitch: 6), to: .start, in: Self.craigh, step: step)?.cursor }
        #expect(landed(.one) == Cursor(row: 5, run: 1, stitch: 6) && landed(.five) == Cursor(row: 5, run: 1, stitch: 5))
        #expect(landed(.ten) == Self.eight && landed(.wholeRun) == Self.eight)
    }

    /// Over whole rows of every kind of segment, each tap moves on and Back retraces it.
    @Test(arguments: CountStep.allCases) func backRetracesEveryTapOfARow(_ step: CountStep) {
        for row in [5, 42, 178] {
            var path = [Cursor(row: row, run: 0)]
            while let s = WorkEngine.apply(.advance, to: path.last!, in: Self.craigh, step: step), !s.startedNewRow { path.append(s.cursor) }
            #expect(path.last == Cursor(row: row, run: Self.craigh.pass(at: row)!.runs.count))
            var back = path.last!
            for expected in path.dropLast().reversed() {
                back = WorkEngine.apply(.back, to: back, in: Self.craigh, step: step)!.cursor
                #expect(back == expected)
            }
        }
    }

    // MARK: repeats (#81)

    // Craigh na Dun Row 178: runs 0-2 plain, then `1G 3Y 1G 2Y` ×22 (runs 3..<91), then four plain runs.
    // Row 179: four plain runs, then `5Y 2G` ×22 (runs 4..<48), then five plain runs.
    static let rep178 = Segments.of(craigh.pass(at: 178)!).first { $0.kind == .repeat }!

    /// Taps from a row's first run to its boundary position.
    private static func tapsToTheTurn(row: Int, perRepetition: Bool) -> Int {
        var cursor = Cursor(row: row, run: 0)
        var taps = 0
        while let step = WorkEngine.apply(.advance, to: cursor, in: craigh, perRepetition: perRepetition), !step.atBoundary {
            cursor = step.cursor; taps += 1
            precondition(cursor.row == row)
        }
        return taps + 1
    }

    @Test func aTapPerRepetitionCutsTheBorderRows() {
        #expect(Self.rep178.period == 4 && Self.rep178.repetitions == 22 && Self.rep178.runs == 3..<91)
        #expect(Self.tapsToTheTurn(row: 178, perRepetition: true) == 29)
        #expect(Self.tapsToTheTurn(row: 178, perRepetition: false) == 95)
        #expect(Self.tapsToTheTurn(row: 179, perRepetition: true) == 31)
        #expect(Self.tapsToTheTurn(row: 179, perRepetition: false) == 53)
    }

    @Test func advanceWalksOneRepetition() {
        // from the first run of repetition 1 to the first run of repetition 2, four runs on
        let step = WorkEngine.apply(.advance, to: Cursor(row: 178, run: 3), in: Self.craigh)
        #expect(step == WorkStep(cursor: Cursor(row: 178, run: 7), kind: .advance, startedNewRow: false, finished: false, runsWalked: 4))
        // a partial repetition (after a jump onto its third run) still lands on the next one's first run
        #expect(WorkEngine.apply(.advance, to: Cursor(row: 178, run: 5), in: Self.craigh)?.cursor == Cursor(row: 178, run: 7))
        // the last repetition leaves the segment
        let last = WorkEngine.apply(.advance, to: Cursor(row: 178, run: 87), in: Self.craigh)
        #expect(last == WorkStep(cursor: Cursor(row: 178, run: 91), kind: .advance, startedNewRow: false, finished: false, runsWalked: 4))
        // the run before the segment is an ordinary tap into it
        #expect(WorkEngine.apply(.advance, to: Cursor(row: 178, run: 2), in: Self.craigh) == WorkStep(cursor: Cursor(row: 178, run: 3), kind: .advance, startedNewRow: false, finished: false))
        // off: one run, as before
        #expect(WorkEngine.apply(.advance, to: Cursor(row: 178, run: 3), in: Self.craigh, perRepetition: false)?.cursor == Cursor(row: 178, run: 4))
    }

    @Test func backReturnsToTheStartOfTheRepetitionBefore() {
        // from the first run of repetition 2 to the first run of repetition 1
        #expect(WorkEngine.apply(.back, to: Cursor(row: 178, run: 7), in: Self.craigh) == WorkStep(cursor: Cursor(row: 178, run: 3), kind: .back, startedNewRow: false, finished: false, runsWalked: 4))
        // from inside a repetition, to its own start
        #expect(WorkEngine.apply(.back, to: Cursor(row: 178, run: 9), in: Self.craigh)?.cursor == Cursor(row: 178, run: 7))
        // from the run after the segment, to the last repetition's start
        #expect(WorkEngine.apply(.back, to: Cursor(row: 178, run: 91), in: Self.craigh)?.cursor == Cursor(row: 178, run: 87))
        // from the first repetition's start, the ordinary run before the segment
        #expect(WorkEngine.apply(.back, to: Cursor(row: 178, run: 3), in: Self.craigh) == WorkStep(cursor: Cursor(row: 178, run: 2), kind: .back, startedNewRow: false, finished: false))
        // off: one run
        #expect(WorkEngine.apply(.back, to: Cursor(row: 178, run: 7), in: Self.craigh, perRepetition: false)?.cursor == Cursor(row: 178, run: 6))
    }

    @Test func advanceAndBackAreInversesAlongARepeat() {
        var cursor = Cursor(row: 178, run: 0)
        var forward: [Cursor] = [cursor]
        while let step = WorkEngine.apply(.advance, to: cursor, in: Self.craigh), !step.atBoundary { cursor = step.cursor; forward.append(cursor) }
        var backward: [Cursor] = [cursor]
        while cursor != Cursor(row: 178, run: 0), let step = WorkEngine.apply(.back, to: cursor, in: Self.craigh) { cursor = step.cursor; backward.append(cursor) }
        #expect(backward.reversed() == forward)
    }

    @Test func runsWalkedNamesWhatATapDid() {
        #expect(WorkEngine.apply(.advance, to: Cursor(row: 3, run: 0), in: Self.seq)?.runsWalked == 1)
        #expect(WorkEngine.apply(.advance, to: Self.fill, in: Self.craigh, step: .ten)?.runsWalked == 0)
        #expect(WorkEngine.apply(.advance, to: Cursor(row: 3, run: 3), in: Self.seq)?.runsWalked == 0)   // the turn
        #expect(WorkEngine.apply(.jump(row: 7), to: .start, in: Self.seq)?.runsWalked == 0)
    }

    @Test func invalidCursorIsRejected() {
        #expect(WorkEngine.apply(.advance, to: Cursor(row: 99, run: 0), in: Self.seq) == nil)
        #expect(WorkEngine.apply(.back, to: Cursor(row: 3, run: 9), in: Self.seq) == nil)
        #expect(WorkEngine.apply(.advance, to: Cursor(row: 3, run: 0, stitch: 2), in: Self.seq) == nil)  // 2A has no stitch 2
        #expect(WorkEngine.apply(.jump(row: 1), to: Cursor(row: 99, run: 0), in: Self.seq) == nil)
    }

    @Test func emptySequenceIsNeverFinished() {
        #expect(!WorkEngine.isFinished(.start, in: WorkSequence(passes: [])))
    }

    /// A shaped row is walked on its stitches only: Done goes run to run, then to the boundary,
    /// then to the next row's first stitched run, and never to a cell of the ground.
    @Test func doneWalksOnlyStitchedCells() throws {
        let seq = try WorkSequence(chart: Chart.load(Fixtures.data("shaped-basic.chart.json")))
        var cursor = Cursor.start
        var visited: [Int] = []   // x0 of every run the cursor stands on
        while !WorkEngine.isFinished(cursor, in: seq) {
            let pass = try #require(seq.pass(at: cursor.row))
            if cursor.run < pass.runs.count { visited.append(try #require(pass.runs[cursor.run].x0)) }
            cursor = try #require(WorkEngine.apply(.advance, to: cursor, in: seq, step: .wholeRun)).cursor
        }
        #expect(visited == [2, 1, 4, 3, 0, 1, 3, 4, 2])
    }
}
