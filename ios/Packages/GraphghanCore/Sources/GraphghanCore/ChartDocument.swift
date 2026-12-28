import Foundation

/// A chart document exactly as written (schema 2 or 3). Unknown keys are ignored; `technique` and
/// `passes` are kept raw because the chart id hashes them verbatim.
public struct ChartDocument: Decodable, Sendable {
    public struct PatternInfo: Decodable, Sendable {
        public let id: String
        public let title: String
        public let version: String
        public let author: String?
        public let license: String?
        public let dedication: String?
        public let quote: String?
        public let url: String?
        public let craft: String?
        public let language: String?
    }

    public struct CellDeclaration: Decodable, Sendable, Equatable {
        public let kind: CellKind

        enum CodingKeys: String, CodingKey { case kind }

        /// Decodes `kind` from its raw string rather than relying on `CellKind`'s synthesized
        /// decoding, so an out-of-enum value refuses with the typed `ChartError.unsupportedCellKind`
        /// (spec §4.1) instead of a bare `DecodingError`.
        public init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            let raw = try c.decode(String.self, forKey: .kind)
            guard let kind = CellKind(rawValue: raw) else { throw ChartError.unsupportedCellKind(raw) }
            self.kind = kind
        }
    }

    /// `chart.cell` is kept two ways: `cell` typed, for reading the kind, and `cellRaw` as the
    /// untouched JSON, because the chart id must hash the exact bytes Python hashed. Synthesized
    /// `Decodable` cannot map two properties to one key, so this decodes both explicitly.
    public struct ChartInfo: Decodable, Sendable {
        public let id: String
        public let variant: String?
        public let gaugeKey: String?
        public let width: Int
        public let height: Int
        public let cell: CellDeclaration?
        public let cellRaw: JSONValue?
        enum CodingKeys: String, CodingKey { case id, variant, gaugeKey = "gauge_key", width, height, cell }

        public init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            id = try c.decode(String.self, forKey: .id)
            variant = try c.decodeIfPresent(String.self, forKey: .variant)
            gaugeKey = try c.decodeIfPresent(String.self, forKey: .gaugeKey)
            width = try c.decode(Int.self, forKey: .width)
            height = try c.decode(Int.self, forKey: .height)
            cell = try c.decodeIfPresent(CellDeclaration.self, forKey: .cell)
            cellRaw = try c.decodeIfPresent(JSONValue.self, forKey: .cell)
        }
    }

    public struct GeneratorInfo: Decodable, Sendable {
        public let name: String?
        public let version: String?
    }

    public struct PaletteEntry: Decodable, Sendable, Equatable {
        public struct Thread: Decodable, Sendable, Equatable {
            public let system: String
            public let number: String
        }
        public let code: String
        public let name: String
        public let hex: String
        public let yarn: [String: String]?
        public let thread: Thread?
        public let use: String?
        public let symbol: String?
        /// `false` marks a shaped piece's ground (schema 3); absent means a yarn.
        public let stitch: Bool?
    }

    public struct Layer: Decodable, Sendable, Equatable {
        public let legend: [String: String]
        public let rows: [String]
    }

    public struct Gauge: Decodable, Sendable, Equatable {
        public struct Over: Decodable, Sendable, Equatable {
            public let value: Double
            public let unit: String
            enum CodingKeys: String, CodingKey { case value, unit }

            public init(from decoder: Decoder) throws {
                guard let c = try? decoder.container(keyedBy: CodingKeys.self) else { throw ChartError.invalidGauge(field: "over") }
                value = try Gauge.positive(c, .value, field: "over.value")
                guard let unit = try? c.decode(String.self, forKey: .unit) else { throw ChartError.invalidGauge(field: "over.unit") }
                guard ["in", "cm"].contains(unit) else { throw ChartError.unsupportedGaugeUnit(unit) }
                self.unit = unit
            }
        }
        /// What `stitches` and `rows` may count. Closed, like `CellKind`: an unknown value refuses
        /// the document instead of quietly withholding its size (#65).
        static let units = ["stitches", "tiles", "repeats", "rounds"]
        public let stitches: Double
        public let rows: Double
        public let over: Over
        public let stitch: String?
        public let hook: String?
        public let yarnWeight: String?
        public let unit: String?
        public let stitchName: String?
        public let terms: Terms?
        public let termsAlso: Terms?
        /// nil when absent — and when present but not understood (an unknown `kind`, a missing
        /// `chain`), so a future kind reads as "no boundary" instead of failing the chart.
        public let boundary: Boundary?

        enum CodingKeys: String, CodingKey {
            case stitches, rows, over, stitch, hook, yarnWeight = "yarn_weight"
            case unit, stitchName = "stitch_name", terms, termsAlso = "terms_also", boundary
        }

        public init(from decoder: Decoder) throws {
            guard let c = try? decoder.container(keyedBy: CodingKeys.self) else { throw ChartError.invalidGauge(field: "gauge") }
            stitches = try Gauge.positive(c, .stitches, field: "stitches")
            rows = try Gauge.positive(c, .rows, field: "rows")
            guard Gauge.isPresent(c, .over) else { throw ChartError.invalidGauge(field: "over") }
            over = try c.decode(Over.self, forKey: .over)
            stitch = try c.decodeIfPresent(String.self, forKey: .stitch)
            hook = try c.decodeIfPresent(String.self, forKey: .hook)
            yarnWeight = try c.decodeIfPresent(String.self, forKey: .yarnWeight)
            if Gauge.isPresent(c, .unit) {
                guard let named = try? c.decode(String.self, forKey: .unit) else { throw ChartError.invalidGauge(field: "unit") }
                guard Gauge.units.contains(named) else { throw ChartError.unsupportedGaugeUnit(named) }
                unit = named
            } else {
                unit = nil
            }
            stitchName = try c.decodeIfPresent(String.self, forKey: .stitchName)
            terms = (try? c.decodeIfPresent(Terms.self, forKey: .terms)) ?? nil
            termsAlso = (try? c.decodeIfPresent(Terms.self, forKey: .termsAlso)) ?? nil
            boundary = (try? c.decodeIfPresent(Boundary.self, forKey: .boundary)) ?? nil
        }

        /// The key is there and is not an explicit null, which reads as absent.
        static func isPresent(_ c: KeyedDecodingContainer<CodingKeys>, _ key: CodingKeys) -> Bool {
            c.contains(key) && (try? c.decodeNil(forKey: key)) != true
        }

        /// A finite number above zero. Anything else has no finished size, and is refused with a typed
        /// error so that it carries the code the Python reader gives it.
        static func positive<K: CodingKey>(_ c: KeyedDecodingContainer<K>, _ key: K, field: String) throws -> Double {
            guard let value = try? c.decode(Double.self, forKey: key), value.isFinite, value > 0 else {
                throw ChartError.invalidGauge(field: field)
            }
            return value
        }
    }

    public struct Instruction: Decodable, Sendable, Equatable {
        public let title: String
        public let text: String
    }

    /// Top-level `foundation`: authored, never cross-checked against `chart.width`.
    public struct Foundation: Decodable, Sendable, Equatable {
        public let chain: Int
        public let firstStitchIn: Int?
        public let note: String?
        enum CodingKeys: String, CodingKey { case chain, firstStitchIn = "first_stitch_in", note }

        public init(from decoder: Decoder) throws {
            guard let c = try? decoder.container(keyedBy: CodingKeys.self) else { throw ChartError.invalidFoundation(field: "foundation") }
            chain = try Self.count(c, .chain)
            let hasFirst = c.contains(.firstStitchIn) && (try? c.decodeNil(forKey: .firstStitchIn)) != true
            firstStitchIn = try hasFirst ? Self.count(c, .firstStitchIn) : nil
            note = try c.decodeIfPresent(String.self, forKey: .note)
        }

        private static func count(_ c: KeyedDecodingContainer<CodingKeys>, _ key: CodingKeys) throws -> Int {
            guard let value = try? c.decode(Int.self, forKey: key), value >= 1 else {
                throw ChartError.invalidFoundation(field: key.rawValue)
            }
            return value
        }
    }

    public let schema: Int
    public let pattern: PatternInfo
    public let chart: ChartInfo
    public let generator: GeneratorInfo?
    public let palette: [PaletteEntry]
    public let rows: [String]
    public let layers: [String: Layer]?
    public let gauge: Gauge
    public let technique: JSONValue
    public let passes: JSONValue?
    public let instructions: [Instruction]
    public let foundation: Foundation?
    /// The pattern's own row text, one per pass (schema 3 §Shaped rows); not in the id.
    public let written: [String]?
    /// The numbers the file states about itself, untouched: `Agreement` compares them with the grid,
    /// and nothing else reads them.
    public let stats: JSONValue?
    /// `ext.graphghan.import` and the like; nil when the document has none. Never validated.
    public let ext: JSONValue?

    enum CodingKeys: String, CodingKey {
        case schema, pattern, chart, generator, palette, rows, layers, gauge, technique, passes, instructions, foundation, written, stats, ext
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        schema = try c.decode(Int.self, forKey: .schema)
        pattern = try c.decode(PatternInfo.self, forKey: .pattern)
        chart = try c.decode(ChartInfo.self, forKey: .chart)
        generator = try c.decodeIfPresent(GeneratorInfo.self, forKey: .generator)
        palette = try c.decode([PaletteEntry].self, forKey: .palette)
        rows = try c.decode([String].self, forKey: .rows)
        layers = try c.decodeIfPresent([String: Layer].self, forKey: .layers)
        gauge = try c.decode(Gauge.self, forKey: .gauge)
        technique = try c.decode(JSONValue.self, forKey: .technique)
        let rawPasses = try c.decodeIfPresent(JSONValue.self, forKey: .passes)
        passes = rawPasses == .null ? nil : rawPasses
        instructions = try c.decodeIfPresent([Instruction].self, forKey: .instructions) ?? []
        foundation = try c.decodeIfPresent(Foundation.self, forKey: .foundation)
        written = try c.decodeIfPresent([String].self, forKey: .written)
        stats = (try? c.decodeIfPresent(JSONValue.self, forKey: .stats)) ?? nil  // never a reason not to open
        let rawExt = try c.decodeIfPresent(JSONValue.self, forKey: .ext)
        ext = rawExt == .null ? nil : rawExt
    }

    public static func decode(_ data: Data) throws -> ChartDocument {
        try JSONDecoder().decode(ChartDocument.self, from: data)
    }

    public var techniqueType: String { technique["type"]?.stringValue ?? "" }
    public var techniqueStart: String { technique["start"]?.stringValue ?? "bottom" }
    public var techniqueFirstSide: String { technique["first_side"]?.stringValue ?? "RS" }
    public var techniqueRSDirection: String { technique["rs_direction"]?.stringValue ?? "rtl" }
}
