pragma Singleton
import QtQuick

/*
 * The design tokens the UI is drawn from.
 *
 * Every value here was taken from what the conversational tab already used,
 * by frequency - so adopting these changes nothing on screen. That is
 * deliberate: extracting the tokens and changing the values are two jobs, and
 * doing them at once makes a mistake indistinguishable from an intended
 * change. Adjust after the sweep, not during it.
 *
 * The colours are now theme A, "Steel & White" (2026-11-07): the same light
 * look with more contrast - stronger outlines, a darker stripe, a deeper
 * blue accent - since the panel's glossy screen rules out a dark theme. The
 * use counts beside the colours are from the extraction, not these values.
 *
 * A note on naming: nothing here may start with "on" followed by a capital
 * letter. QML reads that as signal-handler syntax, so a token called
 * `onSurface` - the obvious name, coming from Material - silently evaluates
 * to undefined, with no error and no warning. Hence `foreground`.
 */
QtObject {

    // ── Typography ──────────────────────────────────────────────────────────
    //
    // Five steps.
    //
    // There were three small sizes doing one job - 13, 14 and 15 - and which
    // one a label got depended on the file it was in rather than on what it
    // was. The unit suffix "(mm)" appeared at all three. They are one token
    // now, at 14: the middle of what was there, and the size the strays were
    // already using.

    readonly property string fontFamily: "Noto Sans"

    readonly property int fontXSmall:  12   // the smallest text (counts), where
                                            // 11 and 12 were used interchangeably
    readonly property int fontSmall:   14   // option labels, units, helper text
    readonly property int fontBody:    16   // the default (151 uses)
    readonly property int fontLarge:   18   // sub-headings
    readonly property int fontTitle:   20   // screen titles
    readonly property int fontPromptTitle: 30   // a run prompt's title (Tool Change, Program Completed), read from the machine
    readonly property int fontPromptTool: 30    // the tool number a Tool Change prompt asks for (T13)
    readonly property int fontPromptLine: 20    // the rest of a run prompt's lines

    // ── Metrics ─────────────────────────────────────────────────────────────
    //
    // The heights that actually recur. Interactive controls disagree today -
    // inputs are 48, buttons are 40, and one button is 36 - which is why they
    // are separate tokens rather than one: unifying them is a value change,
    // and this file is where it will happen when you decide to.

    // Buttons had ten heights doing four jobs: 34 and 36; 40, 42 and 44; 48
    // and 50; 70 and 80. Three of those groups are the same button drawn a
    // couple of pixels apart in different files, so they are one token each
    // now. The middle group settles on 44 rather than 40 - it is the largest
    // of the three, and this panel is worked with gloves on.
    readonly property int buttonHeightSmall: 36   // was 34, 36
    readonly property int buttonHeight:      44   // was 40, 42, 44
    readonly property int buttonHeightLarge: 48   // was 48, 50
    readonly property int buttonHeightTouch: 70   // was 70

    readonly property int inputHeight:   48   // NumpadField, parameter rows
    readonly property int rowHeight:     72   // OperationListItem
    readonly property int headerHeight:  56   // screen headers
    readonly property int barHeight:     64   // the app bar and the tab bar
    readonly property int barHeightSmall: 42  // the rapid-override strip
    readonly property int scrollFadeHeight: 40 // scrolling lists, top and bottom
    readonly property int hairline:       1   // separators
    readonly property real disabledOpacity: 0.35
    //: How long a SafetyButton - one that moves the machine - has to be held
    //: before it acts, in ms: its fill's time, and what its hint says.
    readonly property int safetyHoldMs: 2000

    // Four steps, from what is actually drawn: 6 (41 uses), 8 (29), 4 (12),
    // 10 (7). The first scale here guessed 2/6/10 and had no token for 8,
    // which is the second commonest corner in the app.
    readonly property int radiusSmall:    4
    readonly property int radius:         6
    readonly property int radiusLarge:    8
    readonly property int radiusXLarge:  10

    // Spacing is deliberately only these four. The gaps in the app run 4, 6,
    // 8, 10, 12, 16, 20, 24, 30 - which is not a scale, it is ad hoc. Only
    // exact matches are tokenised; folding 10 into 12 or 6 into 8 would move
    // layouts, and that is a decision rather than a rename.
    readonly property int spacingSmall:   8
    readonly property int spacing:       12
    readonly property int spacingLarge:  16
    readonly property int margin:        24
    //: between two panes or cards of a screen: the window's background
    //: showing between them (the app shell's padding round them is as wide)
    readonly property int paneGap:        6
    //: what is laid inside a card (Card) - a list's column titles and rows -
    //: this far in from its outline, so square corners stay inside its
    //: rounded ones
    readonly property int cardInset:      3
    //: a pane's content - an editor's form, a canvas, the code - this far in
    //: from the pane's outline
    readonly property int paneInset:     10
    //: a quick change of state shown: a switch flipping, a fill emptying
    readonly property int animationFast: 150
    //: inside the box a conversational operation's canvas is drawn in
    //: (CanvasCard): the canvas this far in from its outline
    readonly property int canvasBoxPadding: 6
    // inside the Manual Turning DRO's boxes - the machine coordinates', the
    // work coordinates' - all round their values and buttons
    readonly property int droBoxPadding: 8
    // the title bar's actions in from its edges - the menu's, on the left,
    // is what the Manual Turning DRO lines its axis letters up with
    readonly property int titleBarMargin: 16

    // The zoom in, zoom out, fit and mirror buttons over every profile
    // canvas and the backplot: each one's side, how far in from the canvas's
    // left and top edges the row of them is, and the gap between two.
    readonly property int zoomInOutFitMirrorButtonSize:       48
    readonly property int zoomInOutFitMirrorButtonMarginLeft: 16
    readonly property int zoomInOutFitMirrorButtonMarginTop:  16
    readonly property int zoomInOutFitMirrorButtonSpacing:    16

    // ── Surfaces ────────────────────────────────────────────────────────────

    readonly property color surface:        "#ffffff"   // 15 uses
    readonly property color surfaceAlt:     "#f3f5f8"   // 14
    readonly property color surfaceSunken:  "#e8ecf1"
    readonly property color surfaceInverse: "#202225"   // 5 - the dark dialogs
    //: a shadow under something raised, as a switch's knob
    readonly property color shadow:         "#2e000000"

    // ── Lines ───────────────────────────────────────────────────────────────

    readonly property color outline:        "#9aa5b3"   // 32 - the commonest
    readonly property color outlineStrong:  "#7e8b9c"   // 13
    readonly property color separator:      "#c6cdd7"   // 10
    readonly property color outlineInverse: "#3a3d41"   // 11 - on dark dialogs
    readonly property color outlineDisabled:"#dde2e8"

    //: The border of a raised dialog and of the buttons inside it. A touch
    //: bluer than outlineStrong, which is what the numpad has always used and
    //: what the other dialogs now match.
    readonly property color dialogBorder:   "#7e8b9c"

    // ── Text ────────────────────────────────────────────────────────────────

    readonly property color foreground:        "#0f172a"   // 7
    readonly property color foregroundStrong:  "#0f172a"   // 4
    readonly property color foregroundMuted:   "#4a5565"   // 6
    readonly property color foregroundFaint:   "#8a94a3"   // placeholders
    readonly property color foregroundOnAccent:"#ffffff"
    readonly property color foregroundInverse: "#e8eaed"   // on dark dialogs

    // ── Accent and interaction states ───────────────────────────────────────

    readonly property color accent:        "#1d4ed8"   // 9
    readonly property color accentStrong:  "#1e40af"   // 6
    readonly property color accentSoft:    "#d3e2ff"   // 7 - pressed fill
    readonly property color accentBorder:  "#7fa2ee"   // 9 - pressed border
    readonly property color selection:     "#d3e2ff"   // 10
    readonly property color lifted:        "#fff3e0"   // a list row being dragged to a new place
    readonly property color hover:         "#e3e9f3"   // 5
    readonly property color focusBorder:   "#1d4ed8"   // NumpadField focus

    // ── Semantic ────────────────────────────────────────────────────────────

    readonly property color success:    "#2e7d32"   // 5 - confirm
    readonly property color blendStroke: "#D97706"  // a selected blend's line on the canvas
    //: blendStroke at 15% over white: a blend's card
    readonly property color blendSoft:  "#F9EBDA"
    //: blendStroke at 30%, see-through: what stands for a blend on another card
    readonly property color blendTint:  "#4DD97706"
    readonly property color ink:        "#000000"   // a card's number
    readonly property color cardDivider: "#c6cdd7"  // inside a Define Profile's card
    readonly property color danger:     "#c62828"   // 10 - delete, abort
    readonly property color dangerSoft: "#ffebee"   // 4
    readonly property color dangerPressed: "#b71c1c"
    readonly property color redHighlight: "#ff0000"   // the tool tip cross
    readonly property color limitReached: "#ff0000"   // a limit the axis is on (LimitFrame)
    readonly property color warning:    "#ff9800"   // the manual tab already
                                                    // called this warningColor
                                                    // in three files
    //: Behind the text a search found: a highlighter's yellow
    readonly property color searchMatch: "#fde047"

    // ── Manual tab ──────────────────────────────────────────────────────────

    //: A border that marks the selected one of several, in the tool library.
    //: Darker than outlineStrong on purpose - it has to read as chosen.
    readonly property color outlineEmphasis: "#5b6878"

    //: The on-screen QWERTY keyboard's keys, which sit on a dark overlay and
    //: so do not follow the light surface tokens.
    readonly property color keySurface:        "#5f6367"
    readonly property color keySurfacePressed: "#8b8f93"

    // ── Primary action ──────────────────────────────────────────────────────
    //
    // The green that marks the main action on a screen: the selected tab's
    // underline, Load Program, Cycle Start, the backplot's own buttons. It is
    // not `success`, which is the confirm green in dialog text - these two
    // were one colour apart and had drifted into doing different jobs.

    readonly property color primary:         "#1e7b3c"
    readonly property color primaryPressed:  "#186531"
    readonly property color primaryDisabled: "#8ea99a"
    readonly property color primaryBorder:   "#2e9a50"

    // ── Theme A: the window, table rows and headers, the current tab ───────
    //
    // Behind the panels, darker than they are, so each panel stands out
    // from the gaps between them instead of melting into them.
    readonly property color windowBackground: "#b8c2ce"
    //: List and table rows alternate surface (white) and this.
    readonly property color rowStripe:        "#e8ecf1"
    //: The band of column titles above a table or list, its text and the
    //: lines between its columns.
    readonly property color tableHeader:           "#3e4c5e"
    readonly property color tableHeaderForeground: "#ffffff"
    readonly property color tableHeaderDivider:    "#5e6c7e"
    //: The column titles' size, bold, in the app's font: the programs list,
    //: the operations list and the file list all use it.
    readonly property int tableHeaderFontSize: fontBody
    //: The bottom bar's current tab: its fill, its label and the bar along
    //: its top.
    readonly property color tabActive:           "#1d4ed8"
    readonly property color tabActiveForeground: "#ffffff"
    readonly property color tabActiveEdge:       "#1e40af"

    // ── Predefined positions ────────────────────────────────────────────────
    //
    // Each position's colour wherever it is shown on the Manual Turning tab:
    // its target and name on the Machine Limits canvas, its card (with its
    // TeachIn), and its Move to button (SafetyButton) - border and fill.
    readonly property color positionToolChange: "#e65100"   // M6
    readonly property color positionG28:        "#6a1b9a"
    readonly property color positionG30:        "#00838f"

    //: An on / off switch's track (ToggleSwitch): on, and off.
    readonly property color switchOn:  "#34c759"
    readonly property color switchOff: "#dcdfe4"

    //: Muted body text on the programs and dev screens - a slate, where
    //: foregroundMuted is a neutral grey.
    readonly property color foregroundSubtle: "#334155"
}
