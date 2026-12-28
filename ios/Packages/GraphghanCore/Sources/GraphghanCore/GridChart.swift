import Foundation

/// `ext.graphghan.import` (phone import spec §6.3): where the chart came from and how far the
/// written rows were checked against it. The chart id ignores it; the detail screen reads it.
public struct ImportRecord: Sendable, Equatable {
    /// `noRows` is the spec's `none`: the pages had no written rows to check. (Not named
    /// `none`: `record?.check == .none` would compare against nil.)
    public enum Check: String, Sendable { case finished, stopped, unavailable, noRows = "none" }
    public var grid: Bool
    public var check: Check
    /// The highest row number compared, and how many written rows the pages hold.
    public var rowsChecked: Int
    public var rowsTotal: Int
    public var rowsDisagree: [Int]
    /// Rows the reader handed back unread. They are left out of the comparison rather than
    /// cancelling it: two rows a model would not read should not cost the maker the other
    /// seventy-five (#176).
    public var rowsUnread: Int
    public var gaugePrinted: Bool
    /// What was read, of `picture`, `rows` and `totals`; empty in a record made before #264.
    public var readings: [String] = []
    /// The rows that differed and that the maker has settled, either way.
    public var rowsAnswered: [Int] = []
    /// The rows that differ and that nobody has settled.
    public var openRows: [Int] { rowsDisagree.filter { !rowsAnswered.contains($0) } }
    /// One record for two pieces that came out as the same chart: every row either check asked about, and
    /// settled only where neither has it open.
    public func joined(with other: ImportRecord) -> ImportRecord {
        var out = self
        out.rowsDisagree = Set(rowsDisagree + other.rowsDisagree).sorted()
        out.rowsAnswered = Set(rowsAnswered + other.rowsAnswered).subtracting(openRows + other.openRows).sorted()
        return out
    }
    /// Why the rows could not be compared at all, when they could not: a question about the whole chart.
    public var problem: String?

    /// The one `problem` the app words for the maker rather than reporting as it stands: the
    /// on-device model refused every attempt because it is being asked too often (#176). The
    /// reader writes the same words on each row it gave up on (`ProseReader.busyMessage`), which
    /// is where the importer gets them; keeping it a `problem` keeps the record's shape (§6.3).
    public static let modelBusy = "the on-device model is busy"
    /// What the sheet and the detail screen say for it: a state that passes, not a fault.
    public static let modelBusySentence = "The on-device model is busy; try the check again in a minute."

    public init(grid: Bool, check: Check, rowsChecked: Int, rowsTotal: Int, rowsDisagree: [Int],
                rowsUnread: Int = 0, gaugePrinted: Bool, problem: String?) {
        self.rowsUnread = rowsUnread
        self.grid = grid
        self.check = check
        self.rowsChecked = rowsChecked
        self.rowsTotal = rowsTotal
        self.rowsDisagree = rowsDisagree
        self.gaugePrinted = gaugePrinted
        self.problem = problem
    }

    public func json() -> JSONValue {
        var o: [String: JSONValue] = [
            "source": .string("pdf"), "grid": .bool(grid), "check": .string(check.rawValue),
            "rows_checked": .int(rowsChecked), "rows_total": .int(rowsTotal),
            "rows_disagree": .array(rowsDisagree.map(JSONValue.int)), "rows_unread": .int(rowsUnread),
            "gauge_printed": .bool(gaugePrinted),
        ]
        if !readings.isEmpty { o["readings"] = .array(readings.map(JSONValue.string)) }
        if !rowsAnswered.isEmpty { o["rows_answered"] = .array(rowsAnswered.map(JSONValue.int)) }
        if let problem { o["problem"] = .string(problem) }
        return .object(["graphghan": .object(["import": .object(o)])])
    }

    /// The record inside a chart document's `ext`, or nil when it has none.
    public init?(json ext: JSONValue?) {
        guard let o = ext?["graphghan"]?["import"], let check = Check(rawValue: o["check"]?.stringValue ?? "") else { return nil }
        self.init(grid: o["grid"]?.boolValue ?? false, check: check, rowsChecked: o["rows_checked"]?.intValue ?? 0,
                  rowsTotal: o["rows_total"]?.intValue ?? 0,
                  rowsDisagree: (o["rows_disagree"]?.arrayValue ?? []).compactMap(\.intValue),
                  rowsUnread: o["rows_unread"]?.intValue ?? 0, gaugePrinted: o["gauge_printed"]?.boolValue ?? false,
                  problem: o["problem"]?.stringValue)
        readings = (o["readings"]?.arrayValue ?? []).compactMap(\.stringValue)
        rowsAnswered = (o["rows_answered"]?.arrayValue ?? []).compactMap(\.intValue)
    }

    /// The sentence the sheet and the detail screen show for this record (spec §5.4, §6.3); nil
    /// when there is nothing to say.
    public var sentence: String? {
        let rowsDisagree = openRows
        let disagree = rowsDisagree.isEmpty ? "" : " " + Self.disagreeSentence(rowsDisagree, settled: !rowsAnswered.isEmpty)
        if problem == Self.modelBusy {
            // How far it got before the model stopped answering is the whole of what tells a
            // refusal that began at once apart from one that set in part way down (#176).
            guard rowsChecked > 0, rowsTotal > 0 else { return Self.modelBusySentence }
            return "The on-device model is busy; \(rowsChecked) of \(rowsTotal) written rows were checked. Try the check again in a minute."
        }
        // Some rows unread while the rest were compared: say what was achieved. Reporting that
        // as a failed comparison threw away seventy-five good rows in the telling as well as in
        // the code (#176).
        // `rowsChecked > 0` is what says a comparison actually happened. Without it this branch
        // ran for a check that came back incomparable and told the maker "the rest agree with
        // the chart" when nothing had been compared at all (#176).
        // A record made on a Mac gives no reason.
        if rowsUnread > 0, rowsChecked > 0 {
            let lost = "\(rowsUnread) written row\(rowsUnread == 1 ? "" : "s") couldn't be read\(problem.map { " (\($0))" } ?? "")."
            // A check that was stopped part way has rows nobody looked at, and they are not
            // "the rest agree": only the rows actually reached were compared.
            if check == .stopped, rowsChecked < rowsTotal {
                return lost + " Checked up to row \(rowsChecked); \(rowsChecked + 1)–\(rowsTotal) not checked." + disagree
            }
            if rowsDisagree.isEmpty { return lost + (rowsAnswered.isEmpty ? " The rest agree with the chart." : " You settled every other row that differed.") }
            return lost + disagree
        }
        // A question about the whole chart is a sentence of its own (#264).
        if let problem, problem.hasSuffix("."), !readings.isEmpty {
            let lost = rowsUnread > 0 ? " \(rowsUnread) row\(rowsUnread == 1 ? "" : "s") could not be read at all." : ""
            return problem + lost + (rowsDisagree.isEmpty ? " The chart is as drawn." : disagree)
        }
        if let problem {
            let lost = rowsUnread > 0 ? " \(rowsUnread) row\(rowsUnread == 1 ? "" : "s") could not be read at all." : ""
            return "Written rows could not be compared with the chart: \(problem)." + lost
        }
        if rowsDisagree.isEmpty, !rowsAnswered.isEmpty, check == .finished {
            return "You settled every row that differed from its written instructions."
        }
        switch check {
        case .noRows: return nil
        case .unavailable: return "Written rows not checked on this iPhone."
        case .stopped where rowsChecked < rowsTotal:
            return "Written rows checked up to row \(rowsChecked); \(rowsChecked + 1)–\(rowsTotal) not checked." + disagree
        case .stopped: return rowsDisagree.isEmpty ? nil : Self.disagreeSentence(rowsDisagree, settled: !rowsAnswered.isEmpty)  // stopped after the last row: nothing unchecked
        case .finished: return rowsDisagree.isEmpty ? nil : Self.disagreeSentence(rowsDisagree, settled: !rowsAnswered.isEmpty)
        }
    }

    /// "Rows 12, 40 and 41 disagree with the chart. The chart is as drawn; check those rows against the PDF."
    /// `settled`: the maker took other rows as written, so not all of the chart is as drawn.
    static func disagreeSentence(_ rows: [Int], settled: Bool = false) -> String {
        let list: String
        switch rows.count {
        case 1: list = "Row \(rows[0]) disagrees"
        case 2: list = "Rows \(rows[0]) and \(rows[1]) disagree"
        default: list = "Rows " + rows.dropLast().map(String.init).joined(separator: ", ") + " and \(rows[rows.count - 1]) disagree"
        }
        if settled {
            return "\(list) with the chart. " + (rows.count == 1 ? "It was left as drawn; check it against the PDF." : "They were left as drawn; check them against the PDF.")
        }
        return "\(list) with the chart. The chart is as drawn; check those rows against the PDF."
    }
}

/// A grid region on a page as the chart the library stores (phone import spec §4.2): colours
/// clustered by frequency and coded A, B, …, named by the nearest named colour, the format's
/// default gauge since a picture prints none.
public enum GridChart {
    /// Throws `GridColoursError.tooManyColours` for a grid of more than 256 flat colours.
    public static func draft(image: GridImage, region: Region, title: String) throws -> (draft: ChartDraft, cells: [UInt8], warnings: [String]) {
        let samples = GridReader.readRegion(image, region)
        let (grid, hexes, warnings) = try GridColours.clusterPalette(samples)
        // The hexes are `GridColours.hex` output, so each has a name; the code is the fallback in case.
        var palette = hexes.enumerated().map { ChartDraft.Palette(code: GridColours.code($0.offset), name: GridColours.nameColour($0.element) ?? GridColours.code($0.offset), hex: $0.element) }
        // A shaped piece's background stays a palette colour so the grid stays rectangular, marked
        // as no yarn (#205); working around those cells is #37.
        if let bg = RowsChart.noStitch(of: grid.flatMap { $0 }, width: region.cols, height: region.rows) { palette[Int(bg)].use = ChartDraft.Palette.noStitch }
        let codes = palette.map(\.code)
        let rows = grid.map { row -> String in
            var runs: [(code: String, count: Int)] = []
            for c in row {
                if let last = runs.last, last.code == codes[Int(c)] { runs[runs.count - 1].count += 1 } else { runs.append((codes[Int(c)], 1)) }
            }
            return ChartWriter.runString(runs)
        }
        var gauge = ChartDraft.Gauge()
        gauge.stitch = "sc"
        let record = ImportRecord(grid: true, check: .noRows, rowsChecked: 0, rowsTotal: 0, rowsDisagree: [], gaugePrinted: false, problem: nil)
        let draft = ChartDraft(pattern: .init(id: "", title: title, version: "0.1.0"), palette: palette, rows: rows,
                               width: region.cols, height: region.rows, gauge: gauge, ext: record.json())
        return (draft, grid.flatMap { $0 }, region.warnings + warnings)
    }
}
