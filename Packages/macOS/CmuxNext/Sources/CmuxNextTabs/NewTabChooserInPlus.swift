import AppKit
import CmuxNextDesign

/// The + ⌄ with no room kept for a hidden ⌄ (Leo 2026-12-14: "there's this gap? i know the gap is for the chevron and
/// stuff, but like... i feel like it's really awkward at narrower widths"): with `tabs.chevronOnHover` (the default) the
/// ⌄ shows on hover inside the +'s own box, its trailing part, and the + leans to the box's leading side while it shows.
@MainActor
enum NewTabChooserInPlus {
    /// The ⌄ draws inside the +'s box: it shows only on hover.
    static func applies(_ strip: TabStripView) -> Bool { strip.showsTypeChooser && TabTunables.chevronOnHover.value }

    /// The ⌄'s part of the + box, its trailing part.
    static func width(_ strip: TabStripView) -> CGFloat { (strip.metrics.newTabButtonWidth * 0.45).rounded() }

    /// The ⌄'s frame beside (or, ``applies(_:)``, inside) the + at `buttonFrame`.
    static func frame(beside buttonFrame: CGRect, in strip: TabStripView) -> CGRect {
        guard applies(strip) else {
            return CGRect(x: buttonFrame.maxX, y: buttonFrame.minY, width: strip.newTabControlsWidth - buttonFrame.width,
                          height: buttonFrame.height)
        }
        let side = width(strip)
        return CGRect(x: buttonFrame.maxX - side, y: buttonFrame.minY, width: side, height: buttonFrame.height)
    }

    /// A hidden ⌄ inside the + never takes the +'s click.
    static func hits(_ strip: TabStripView) -> Bool { !applies(strip) || strip.newTabMenuButton.alphaValue > 0 }

    /// Draws the ⌄ inside the + or beside it; true while the strip, not its reveal, sets the ⌄'s alpha.
    static func sync(_ strip: TabStripView) -> Bool {
        strip.newTabMenuButton.inline = applies(strip)
        lean(strip)
        return HoverReveal.owner(of: strip.newTabMenuButton) == nil
    }

    /// Shows or hides the ⌄, the + leaning aside while it shows inside its box.
    static func reveal(_ shows: Bool, in strip: TabStripView) {
        strip.newTabMenuButton.alphaValue = shows ? 1 : 0
        lean(strip)
    }

    private static func lean(_ strip: TabStripView) {
        let shows = applies(strip) && strip.newTabMenuButton.alphaValue > 0
        strip.newTabButton.glyphLean = shows ? (width(strip) / 2).rounded() : 0
    }
}
