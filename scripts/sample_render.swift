// sample_render.swift — 표본 페이지 일괄 추출기 (PDFKit + CoreGraphics)
//
// 표준입력으로 "<pdf_path>\t<page_1based>\t<out_dir>" 줄을 받아 각 페이지를
//   <out_dir>/page.pdf  (원본 크기 단일 페이지 PDF)
//   <out_dir>/page.png  (scale 배 고해상도 PNG)
// 로 저장하고, 한 줄에 하나씩 JSON 결과를 표준출력에 쓴다.
//   {"pdf":..., "page":N, "out":..., "ok":true, "width":W, "height":H, "ink":0.0123}
// ink = 휘도 200 미만 픽셀 비율(4픽셀 간격 표본) — 빈 페이지 판정(사전 등록 적격성 규칙)에 쓴다.
//
// 빌드: swiftc -O scripts/sample_render.swift -o scripts/.build/sample_render
// 사용: printf 'a.pdf\t12\tout/p12\n' | sample_render [--scale 2.5]

import AppKit
import Foundation
import PDFKit

var scale: CGFloat = 2.5
var argv = CommandLine.arguments.dropFirst()
while let arg = argv.first {
    argv = argv.dropFirst()
    if arg == "--scale", let v = argv.first, let d = Double(v) {
        scale = CGFloat(d)
        argv = argv.dropFirst()
    }
}

func emit(_ dict: [String: Any]) {
    if let data = try? JSONSerialization.data(withJSONObject: dict, options: [.sortedKeys]),
       let line = String(data: data, encoding: .utf8) {
        print(line)
        fflush(stdout)
    }
}

var docs: [String: PDFDocument] = [:]
let fm = FileManager.default

while let raw = readLine() {
    let parts = raw.split(separator: "\t", omittingEmptySubsequences: false).map(String.init)
    guard parts.count >= 3, let pageNum = Int(parts[1]) else { continue }
    let (pdfPath, outDir) = (parts[0], parts[2])
    var result: [String: Any] = ["pdf": pdfPath, "page": pageNum, "out": outDir, "ok": false]

    let doc: PDFDocument? = docs[pdfPath] ?? {
        let d = PDFDocument(url: URL(fileURLWithPath: pdfPath))
        if let d = d { docs[pdfPath] = d }
        return d
    }()
    guard let doc = doc, let page = doc.page(at: pageNum - 1) else {
        result["error"] = "cannot open page"
        emit(result)
        continue
    }

    do {
        try fm.createDirectory(atPath: outDir, withIntermediateDirectories: true)

        // 1) 단일 페이지 PDF
        let single = PDFDocument()
        if let copy = page.copy() as? PDFPage {
            single.insert(copy, at: 0)
        }
        guard single.write(to: URL(fileURLWithPath: outDir + "/page.pdf")) else {
            throw NSError(domain: "render", code: 1, userInfo: [NSLocalizedDescriptionKey: "pdf write failed"])
        }

        // 2) 고해상도 PNG (흰 배경, 회전 반영)
        let box = page.bounds(for: .mediaBox)
        let rotated = page.rotation % 180 != 0
        let wPt = rotated ? box.height : box.width
        let hPt = rotated ? box.width : box.height
        let w = Int((wPt * scale).rounded())
        let h = Int((hPt * scale).rounded())
        guard let ctx = CGContext(
            data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
            space: CGColorSpace(name: CGColorSpace.sRGB)!,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else {
            throw NSError(domain: "render", code: 2, userInfo: [NSLocalizedDescriptionKey: "context failed"])
        }
        ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
        ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
        ctx.interpolationQuality = .high
        ctx.scaleBy(x: scale, y: scale)
        page.draw(with: .mediaBox, to: ctx)

        // 3) 잉크 비율
        var dark = 0
        var total = 0
        if let data = ctx.data {
            let px = data.bindMemory(to: UInt8.self, capacity: w * h * 4)
            var y = 0
            while y < h {
                var x = 0
                while x < w {
                    let o = (y * w + x) * 4
                    let lum = 0.299 * Double(px[o]) + 0.587 * Double(px[o + 1]) + 0.114 * Double(px[o + 2])
                    if lum < 200 { dark += 1 }
                    total += 1
                    x += 4
                }
                y += 4
            }
        }

        guard let image = ctx.makeImage(),
              let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else {
            throw NSError(domain: "render", code: 3, userInfo: [NSLocalizedDescriptionKey: "png encode failed"])
        }
        try png.write(to: URL(fileURLWithPath: outDir + "/page.png"))

        result["ok"] = true
        result["width"] = w
        result["height"] = h
        result["ink"] = total > 0 ? Double(dark) / Double(total) : 0
        result["text"] = page.string ?? ""
    } catch {
        result["error"] = error.localizedDescription
    }
    emit(result)
}
