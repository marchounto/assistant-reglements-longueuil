import Foundation
import PDFKit
import Vision
import AppKit

struct PageOCR: Codable {
    let page_number: Int
    let text: String
}

let args = CommandLine.arguments
guard args.count >= 2 else {
    fputs("Usage: swift ocr_macos.swift <pdf_path> [max_pages]\n", stderr)
    exit(1)
}

let pdfURL = URL(fileURLWithPath: args[1])
let maxPages = args.count >= 3 ? (Int(args[2]) ?? Int.max) : Int.max

guard let doc = PDFDocument(url: pdfURL) else {
    fputs("Erreur: impossible d'ouvrir \(pdfURL.path)\n", stderr)
    exit(1)
}

let totalPages = min(doc.pageCount, maxPages)
var results: [PageOCR] = []

for i in 0..<totalPages {
    autoreleasepool {
        guard let page = doc.page(at: i) else { return }
        let bounds = page.bounds(for: .mediaBox)
        let scale: CGFloat = 2.0
        let width = Int(bounds.width * scale)
        let height = Int(bounds.height * scale)

        guard let colorSpace = CGColorSpace(name: CGColorSpace.sRGB),
              let ctx = CGContext(
                  data: nil,
                  width: width,
                  height: height,
                  bitsPerComponent: 8,
                  bytesPerRow: 0,
                  space: colorSpace,
                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
              ) else { return }

        ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
        ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
        ctx.scaleBy(x: scale, y: scale)
        page.draw(with: .mediaBox, to: ctx)

        guard let cgImage = ctx.makeImage() else { return }

        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.recognitionLanguages = ["fr-CA", "fr-FR", "en-US"]
        request.usesLanguageCorrection = true

        let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
        do {
            try handler.perform([request])
            let observations = request.results ?? []
            let lines = observations.compactMap { $0.topCandidates(1).first?.string }
            results.append(PageOCR(page_number: i + 1, text: lines.joined(separator: "\n")))
        } catch {
            fputs("Erreur OCR page \(i + 1): \(error)\n", stderr)
            results.append(PageOCR(page_number: i + 1, text: ""))
        }
    }
}

let encoder = JSONEncoder()
encoder.outputFormatting = [.prettyPrinted]
if let data = try? encoder.encode(results), let json = String(data: data, encoding: .utf8) {
    print(json)
}
