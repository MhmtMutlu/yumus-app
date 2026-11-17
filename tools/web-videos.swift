// Cuts the site's videos (assets/video) from the app's own simulator recordings, as listed in tools/videos.json.
//
// Each video is a list of segments: a source take, a start, a length, a speed and a square crop. Segments are joined
// with a short crossfade; `loop` blends the end into the start so a muted loop has no seam. Output: H.264 MP4 (plays in
// every browser), no sound (the simulator records none), "fast start" for streaming, and a JPEG poster.
//
// Usage (from the repository root, macOS):
//   swiftc -O tools/web-videos.swift -o /tmp/web-videos && /tmp/web-videos tools/videos.json [video ids…]
// Sources are read from `source_root` in videos.json (the app repository's store/output/creative, not in this repo).
import AVFoundation
import CoreImage
import Foundation
import ImageIO
import UniformTypeIdentifiers

struct Segment: Decodable {
    let src: String
    let start: Double
    let dur: Double
    let speed: Double?
    /// x, y (from the top) and side of a square in source pixels.
    let crop: [Double]
}

struct Video: Decodable {
    let id: String
    let size: Int
    let bitrate: Int
    let fade: Double?
    let loop: Bool?
    /// Output time of the poster frame, seconds.
    let poster: Double
    let segments: [Segment]
}

struct Spec: Decodable {
    let source_root: String
    let out_dir: String
    let fps: Int
    let videos: [Video]
}

func fail(_ message: String) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(1)
}

let args = CommandLine.arguments
guard args.count >= 2 else { fail("usage: web-videos tools/videos.json [ids…]") }
let specURL = URL(fileURLWithPath: args[1])
let repoRoot = specURL.deletingLastPathComponent().deletingLastPathComponent()
let spec: Spec
do { spec = try JSONDecoder().decode(Spec.self, from: Data(contentsOf: specURL)) } catch { fail("videos.json: \(error)") }
let only = Set(args.dropFirst(2))
let sourceRoot = URL(fileURLWithPath: spec.source_root, relativeTo: repoRoot).standardizedFileURL
let outDir = repoRoot.appendingPathComponent(spec.out_dir)
try? FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)

let space = CGColorSpace(name: CGColorSpace.sRGB)!
let context = CIContext(options: [.workingColorSpace: space, .outputColorSpace: space])
var generators: [String: AVAssetImageGenerator] = [:]

func generator(_ src: String) -> AVAssetImageGenerator {
    if let cached = generators[src] { return cached }
    let url = sourceRoot.appendingPathComponent(src)
    guard FileManager.default.fileExists(atPath: url.path) else { fail("missing source \(url.path)") }
    let made = AVAssetImageGenerator(asset: AVURLAsset(url: url))
    made.appliesPreferredTrackTransform = true
    made.requestedTimeToleranceBefore = CMTime(value: 1, timescale: 120)
    made.requestedTimeToleranceAfter = CMTime(value: 1, timescale: 120)
    generators[src] = made
    return made
}

/// The segment's square at a source time, scaled to `side`.
func frame(_ segment: Segment, at time: Double, side: Int) -> CIImage {
    guard segment.crop.count == 3 else { fail("\(segment.src): crop is [x, y, side]") }
    let image: CGImage
    do {
        image = try generator(segment.src).copyCGImage(at: CMTime(seconds: time, preferredTimescale: 600), actualTime: nil)
    } catch { fail("\(segment.src) @ \(time): \(error)") }
    var ci = CIImage(cgImage: image)
    let (x, y, crop) = (segment.crop[0], segment.crop[1], segment.crop[2])
    // Crops are given from the top; Core Image counts from the bottom.
    let rect = CGRect(x: x, y: ci.extent.height - y - crop, width: crop, height: crop)
    guard ci.extent.contains(rect) else { fail("\(segment.src): crop \(segment.crop) leaves the \(ci.extent.size) picture") }
    ci = ci.cropped(to: rect).transformed(by: CGAffineTransform(translationX: -rect.minX, y: -rect.minY))
    let scale = CGFloat(side) / crop
    return ci.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
}

/// Source times of every output frame of a segment.
func times(_ segment: Segment, fps: Int) -> [Double] {
    let speed = segment.speed ?? 1
    let count = Int((segment.dur / speed * Double(fps)).rounded())
    return (0..<count).map { segment.start + Double($0) / Double(fps) * speed }
}

/// The video as a list of frames, each one or two (segment, source time, weight) parts.
typealias Part = (segment: Segment, time: Double, weight: Double)
func timeline(_ video: Video, fps: Int) -> [[Part]] {
    let overlap = Int(((video.fade ?? 0.4) * Double(fps)).rounded())
    var frames: [[Part]] = []
    for (index, segment) in video.segments.enumerated() {
        let own = times(segment, fps: fps)
        guard own.count > 2 * overlap else { fail("\(video.id): segment \(index) is shorter than two fades") }
        if index == 0 || overlap == 0 {
            frames += own.map { [(segment, $0, 1.0)] }
            continue
        }
        // Blend the previous segment's last frames into this one's first.
        let previous = Array(frames.suffix(overlap))
        frames.removeLast(overlap)
        for step in 0..<overlap {
            let weight = Double(step + 1) / Double(overlap + 1)
            frames.append(previous[step].map { ($0.segment, $0.time, $0.weight * (1 - weight)) } + [(segment, own[step], weight)])
        }
        frames += own.dropFirst(overlap).map { [(segment, $0, 1.0)] }
    }
    if video.loop == true, overlap > 0 {
        // The last frames fade into the first, then are dropped: frame N-1 leads straight into frame 0.
        let tail = Array(frames.suffix(overlap))
        frames.removeLast(overlap)
        for step in 0..<overlap {
            let weight = Double(step + 1) / Double(overlap + 1)
            frames[step] = tail[step].map { ($0.segment, $0.time, $0.weight * (1 - weight)) }
                + frames[step].map { ($0.segment, $0.time, $0.weight * weight) }
        }
    }
    return frames
}

func compose(_ parts: [Part], side: Int) -> CIImage {
    var result: CIImage?
    var total = 0.0
    for part in parts where part.weight > 0 {
        let image = frame(part.segment, at: part.time, side: side)
        total += part.weight
        guard let below = result else { result = image; continue }
        // Running mix: keep `below` at total-weight share, the new part at its own share.
        let share = CGFloat(part.weight / total)
        let faded = image.applyingFilter("CIColorMatrix", parameters: ["inputAVector": CIVector(x: 0, y: 0, z: 0, w: share)])
        result = faded.composited(over: below)
    }
    return result ?? CIImage(color: .black).cropped(to: CGRect(x: 0, y: 0, width: side, height: side))
}

func writePoster(_ image: CIImage, to url: URL) {
    guard let cg = context.createCGImage(image, from: image.extent),
          let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.jpeg.identifier as CFString, 1, nil)
    else { fail("poster \(url.lastPathComponent)") }
    CGImageDestinationAddImage(dest, cg, [kCGImageDestinationLossyCompressionQuality: 0.84] as CFDictionary)
    guard CGImageDestinationFinalize(dest) else { fail("poster \(url.lastPathComponent)") }
}

func render(_ video: Video) {
    let fps = spec.fps
    let frames = timeline(video, fps: fps)
    let output = outDir.appendingPathComponent("\(video.id).mp4")
    try? FileManager.default.removeItem(at: output)
    let writer: AVAssetWriter
    do { writer = try AVAssetWriter(outputURL: output, fileType: .mp4) } catch { fail("\(video.id): \(error)") }
    writer.shouldOptimizeForNetworkUse = true
    let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
        AVVideoCodecKey: AVVideoCodecType.h264,
        AVVideoWidthKey: video.size,
        AVVideoHeightKey: video.size,
        AVVideoColorPropertiesKey: [
            AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2,
            AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2,
            AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2,
        ],
        AVVideoCompressionPropertiesKey: [
            AVVideoAverageBitRateKey: video.bitrate,
            AVVideoMaxKeyFrameIntervalKey: fps * 2,
            AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel,
        ],
    ])
    input.expectsMediaDataInRealTime = false
    let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
        kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
        kCVPixelBufferWidthKey as String: video.size,
        kCVPixelBufferHeightKey as String: video.size,
    ])
    writer.add(input)
    guard writer.startWriting() else { fail("\(video.id): \(writer.error?.localizedDescription ?? "cannot write")") }
    writer.startSession(atSourceTime: .zero)
    let posterIndex = min(frames.count - 1, Int(video.poster * Double(fps)))
    for (index, parts) in frames.enumerated() {
        let image = compose(parts, side: video.size)
        if index == posterIndex { writePoster(image, to: outDir.appendingPathComponent("\(video.id).jpg")) }
        while !input.isReadyForMoreMediaData { usleep(2_000) }
        guard let pool = adaptor.pixelBufferPool else { fail("\(video.id): no pixel buffer pool") }
        var buffer: CVPixelBuffer?
        CVPixelBufferPoolCreatePixelBuffer(nil, pool, &buffer)
        guard let buffer else { fail("\(video.id): no pixel buffer") }
        context.render(image, to: buffer, bounds: CGRect(x: 0, y: 0, width: video.size, height: video.size), colorSpace: space)
        adaptor.append(buffer, withPresentationTime: CMTime(value: CMTimeValue(index), timescale: CMTimeScale(fps)))
    }
    input.markAsFinished()
    let done = DispatchSemaphore(value: 0)
    writer.finishWriting { done.signal() }
    done.wait()
    guard writer.status == .completed else { fail("\(video.id): \(writer.error?.localizedDescription ?? "failed")") }
    let bytes = (try? FileManager.default.attributesOfItem(atPath: output.path)[.size] as? Int) ?? 0
    print(String(format: "%@ %.2f s, %.1f MB", video.id, Double(frames.count) / Double(fps), Double(bytes) / 1_048_576))
}

for video in spec.videos where only.isEmpty || only.contains(video.id) {
    render(video)
}
