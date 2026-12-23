// OCR, face detection and masking for images and PDFs with what macOS ships:
// Vision, AppKit and PDFKit through osascript. Nothing is installed or sent.
//
//   osascript -l JavaScript vision.js read <file> <work dir>
//     renders each page to <work dir>/page-N.png and prints
//     {pages: [{image, width, height, words: [{line, start, text, box}], faces: [box]}]}
//   osascript -l JavaScript vision.js mask <job.json>
//     job: {out, pages: [{image, boxes}]}; paints the boxes and writes one PNG or PDF
//   osascript -l JavaScript vision.js text <file.pdf>
//     prints {text} from the PDF's text layer
//
// Boxes are [x, y, width, height] in pixels from the bottom left.
ObjC.import('AppKit')
ObjC.import('Vision')
ObjC.import('PDFKit')

const PDF_SCALE = 2 // 144 dpi
const MAX_PAGES = 100
const MAX_SIDE = 4000

function isPdf(path) {
  return /\.pdf$/i.test(path)
}

// Draw into a fresh bitmap, so rotation is applied and metadata (GPS, author) is gone.
function bitmap(width, height, draw) {
  const rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(
    null, width, height, 8, 4, true, false, $.NSCalibratedRGBColorSpace, 0, 0)
  $.NSGraphicsContext.saveGraphicsState
  $.NSGraphicsContext.setCurrentContext($.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep))
  $.NSColor.whiteColor.set
  $.NSRectFill($.NSMakeRect(0, 0, width, height))
  draw()
  $.NSGraphicsContext.currentContext.flushGraphics
  $.NSGraphicsContext.restoreGraphicsState
  return rep
}

function png(rep) {
  return rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $())
}

function drawImage(image, width, height) {
  image.drawInRectFromRectOperationFraction(
    $.NSMakeRect(0, 0, width, height), $.NSZeroRect, $.NSCompositingOperationSourceOver, 1)
}

function write(data, path) {
  if (!data.writeToFileAtomically($(path), true)) throw new Error('could not write the masked copy')
}

function openPdf(path) {
  const pdf = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath($(path)))
  if (pdf.isNil() || Number(pdf.pageCount) === 0) throw new Error('not a readable PDF')
  if (pdf.isLocked) throw new Error('the PDF is locked with a password')
  return pdf
}

function render(path, dir) {
  const out = []
  if (isPdf(path)) {
    const pdf = openPdf(path)
    const count = Number(pdf.pageCount)
    if (count > MAX_PAGES) throw new Error(`the PDF has ${count} pages; at most ${MAX_PAGES} can be checked. Split it first`)
    for (let i = 0; i < count; i++) {
      const page = pdf.pageAtIndex(i)
      const size = page.boundsForBox($.kPDFDisplayBoxCropBox).size
      const turned = Number(page.rotation) % 180 !== 0
      const w = Number(turned ? size.height : size.width)
      const h = Number(turned ? size.width : size.height)
      const scale = Math.min(PDF_SCALE, MAX_SIDE / Math.max(w, h))
      const width = Math.max(1, Math.round(w * scale))
      const height = Math.max(1, Math.round(h * scale))
      const image = page.thumbnailOfSizeForBox($.NSMakeSize(width, height), $.kPDFDisplayBoxCropBox)
      out.push({ width, height, rep: bitmap(width, height, () => drawImage(image, width, height)) })
    }
  } else {
    const image = $.NSImage.alloc.initWithContentsOfFile($(path))
    if (image.isNil() || Number(image.representations.count) === 0) throw new Error('not a readable image')
    const first = image.representations.objectAtIndex(0)
    // An image rep that knows its pixels; the size alone is in points.
    let width = Number(first.pixelsWide)
    let height = Number(first.pixelsHigh)
    if (!(width > 0 && height > 0)) throw new Error('not a readable image')
    const size = image.size
    if (Number(size.width) > Number(size.height) !== width > height && width !== height) [width, height] = [height, width]
    const scale = Math.min(1, MAX_SIDE / Math.max(width, height))
    width = Math.max(1, Math.round(width * scale))
    height = Math.max(1, Math.round(height * scale))
    out.push({ width, height, rep: bitmap(width, height, () => drawImage(image, width, height)) })
  }
  out.forEach((page, i) => {
    page.image = `${dir}/page-${i + 1}.png`
    write(png(page.rep), page.image)
  })
  return out
}

function pixels(box, page) {
  return [box.origin.x * page.width, box.origin.y * page.height, box.size.width * page.width, box.size.height * page.height].map(Number)
}

// Vision can return nothing without an error where it does not work.
// An empty page counts as empty only if text we drew ourselves is read back.
function checkRecognition(dir) {
  const image = `${dir}/self-check.png`
  const font = $.NSDictionary.dictionaryWithObjectForKey($.NSFont.systemFontOfSize(48), $.NSFontAttributeName)
  write(png(bitmap(600, 120, () => $('Phone 2048').drawAtPointWithAttributes($.NSMakePoint(30, 30), font))), image)
  if (!recognise({ image, width: 600, height: 120 }).words.some(w => w.text === '2048')) {
    throw new Error('text recognition does not work on this system, so the file could not be checked')
  }
}

function recognise(page) {
  const text = $.VNRecognizeTextRequest.alloc.init
  text.recognitionLevel = 0 // accurate
  text.usesLanguageCorrection = false // would "correct" names and numbers
  text.recognitionLanguages = $(['ko-KR', 'en-US'])
  const face = $.VNDetectFaceRectanglesRequest.alloc.init
  const handler = $.VNImageRequestHandler.alloc.initWithURLOptions($.NSURL.fileURLWithPath($(page.image)), $())
  const error = Ref()
  if (!handler.performRequestsError($([text, face]), error)) throw new Error('text recognition failed')
  const words = []
  const lines = text.results
  for (let i = 0; i < Number(lines.count); i++) {
    const best = lines.objectAtIndex(i).topCandidates(1)
    if (!Number(best.count)) continue
    const candidate = best.objectAtIndex(0)
    const string = ObjC.unwrap(candidate.string)
    for (const m of string.matchAll(/\S+/g)) {
      const part = candidate.boundingBoxForRangeError($.NSMakeRange(m.index, m[0].length), null)
      const box = part.isNil() ? lines.objectAtIndex(i).boundingBox : part.boundingBox
      words.push({ line: i, start: m.index, text: m[0], box: pixels(box, page) })
    }
  }
  const faces = []
  for (let i = 0; i < Number(face.results.count); i++) faces.push(pixels(face.results.objectAtIndex(i).boundingBox, page))
  return { image: page.image, width: page.width, height: page.height, words, faces }
}

function mask(job) {
  const pdf = isPdf(job.out) ? $.PDFDocument.alloc.init : null
  job.pages.forEach((page, i) => {
    const source = $.NSBitmapImageRep.imageRepWithContentsOfFile($(page.image))
    if (source.isNil()) throw new Error('could not read a rendered page')
    const width = Number(source.pixelsWide)
    const height = Number(source.pixelsHigh)
    const image = $.NSImage.alloc.initWithSize($.NSMakeSize(width, height))
    image.addRepresentation(source)
    const rep = bitmap(width, height, () => {
      drawImage(image, width, height)
      $.NSColor.blackColor.set
      for (const [x, y, w, h] of page.boxes) $.NSRectFill($.NSMakeRect(x, y, w, h))
    })
    if (!pdf) return write(png(rep), job.out)
    const jpeg = rep.representationUsingTypeProperties($.NSBitmapImageFileTypeJPEG, $({ NSImageCompressionFactor: 0.7 }))
    const flat = $.NSImage.alloc.initWithData(jpeg)
    flat.size = $.NSMakeSize(width / PDF_SCALE, height / PDF_SCALE)
    pdf.insertPageAtIndex($.PDFPage.alloc.initWithImage(flat), i)
  })
  if (pdf && !pdf.writeToFile($(job.out))) throw new Error('could not write the masked copy')
}

function run(argv) {
  const [command, path, dir] = argv
  try {
    if (command === 'read') {
      const pages = render(path, dir).map(recognise)
      if (pages.some(p => !p.words.length)) checkRecognition(dir)
      return JSON.stringify({ pages })
    }
    if (command === 'text') return JSON.stringify({ text: ObjC.unwrap(openPdf(path).string) || '' })
    if (command === 'mask') {
      const raw = $.NSString.stringWithContentsOfFileEncodingError($(path), $.NSUTF8StringEncoding, null)
      mask(JSON.parse(ObjC.unwrap(raw)))
      return JSON.stringify({ ok: true })
    }
    return JSON.stringify({ error: `unknown command ${command}` })
  } catch (e) {
    return JSON.stringify({ error: String(e.message || e) })
  }
}
