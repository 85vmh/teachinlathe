.pragma library
.import TeachInLathe as App

// A cutting tool's titles, coloured part by part. The words are the
// domain's (tooling/model/tool_titles.py), which the tool's view hands over
// in parts, each with its role (`view.titleParts`); this only colours them:
// an insert's family blue, its size in the insert's colour, its corner
// radius green; a threading insert's pitch green; a blade's width, a drill's
// or a reamer's diameter and a tap's thread in the tool's own colour.
//
// `view` is the tool's view - its `card`, a CardKind, says what it is - and
// `theme` the Theme singleton. Rich text, for a Text with StyledText.

function font(color, text) {
    return "<font color='" + color + "'>" + text + "</font>"
}

// The colour of a title part's role, "" for the words between the parts.
function roleColor(role, view, theme) {
    switch (role) {
    case "family":
    case "hand":
        return theme.accentStrong
    case "insert":
        return view.insertBodyColor
    case "thickness":
        return theme.foregroundStrong
    case "radius":
    case "pitch":
        return theme.success
    case "body":
        return view.bodyColor
    }
    return ""
}

function painted(parts, view, theme) {
    var text = ""
    for (var i = 0; i < parts.length; ++i) {
        var color = roleColor(parts[i].role, view, theme)
        text += color ? font(color, parts[i].text) : parts[i].text
    }
    return text
}

// A cutting tool's name as its card heads it: "CCMT 060204", "16ER 1.5",
// "3 mm", "Ø6.8 mm", "M10x1.5".
function richTitle(view, theme) {
    return view ? painted(view.titleParts.card, view, theme) : ""
}

// What a tool is, as the Tool Holders pane heads its box: "Turning Tool",
// "Boring Tool", "Parting Blade" (orientation 6), "Grooving Blade" (8),
// "Trepanning Blade" (5 and 7), "OD Threading", "ID Threading",
// "Drill Tool", "Reamer Tool", "Tap". Plain text.
function kindTitle(view) {
    if (!view)
        return ""
    var Card = App.CardKind
    switch (view.card) {
    case Card.Turning:
        return view.toolType === "boring" ? "Boring Tool" : "Turning Tool"
    case Card.Threading:
        return view.hand === "IR" ? "ID Threading" : "OD Threading"
    case Card.Blade:
        return { 6: "Parting Blade", 8: "Grooving Blade", 5: "Trepanning Blade",
                 7: "Trepanning Blade" }[view.orientation] || "Blade"
    case Card.Drilling:
        return "Drill Tool"
    case Card.Reaming:
        return "Reamer Tool"
    case Card.Tapping:
        return "Tap"
    }
    return ""
}

// A tool's name as the Manual Turning list heads it: what the tool is as
// well as its size - "Turning CCMT 060204", "3mm Grooving/Parting Blade",
// "ER16 OD Threading", "RH Tap M10x1.5mm", "118° RH Drill Ø6.8mm",
// "6.8mm Reamer". Coloured as richTitle colours the card's.
function listTitle(view, theme) {
    return view ? painted(view.titleParts.list, view, theme) : ""
}

// The figures a tool holder's card shows, coloured as a tool's card has them:
// [{ label, value, color }]. An insert's radius and its front and back
// angles (its tip angle is in the title, C(80°)), a threading
// insert's type and pitch, a blade's corner radii, a drill's tip and twist,
// a tap's pitch and hand; none for a reamer.
function figures(view, theme) {
    if (!view)
        return []
    function deg(v) { return Number(Number(v).toFixed(2)) + "°" }
    function len(v) { return Number(Number(v).toFixed(3)) + " mm" }
    function radius(v) { return "R" + Number(Number(v).toFixed(3)) }
    var Card = App.CardKind
    switch (view.card) {
    case Card.Turning:
        var angles = [{ label: "Front:", value: deg(view.frontAngle), color: theme.foreground },
                      { label: "Back:", value: deg(view.backAngle), color: theme.foreground }]
        if (view.isRound)
            return [{ label: "Ø", value: len(view.ic), color: theme.success }].concat(angles)
        return [{ label: "Radius:", value: len(view.noseRadiusMm), color: theme.success }].concat(angles)
    case Card.Threading:
        return [{ label: "Type:", value: view.kind, color: theme.accentStrong },
                { label: "Pitch:", value: len(view.pitch), color: theme.success }]
    case Card.Blade:
        return [{ label: "Left:", value: radius(view.leftRadius), color: theme.success },
                { label: "Right:", value: radius(view.rightRadius), color: theme.success }]
    case Card.Drilling:
        return [{ label: "Tip:", value: Number(view.tipAngle.toFixed(1)) + "°", color: theme.accentStrong },
                { label: "Twist:", value: view.rightHand ? "RH" : "LH", color: theme.foreground }]
    case Card.Tapping:
        return [{ label: "Pitch:", value: String(Number(view.pitch.toFixed(3))), color: theme.success },
                { label: "Thread:", value: view.rightHand ? "RH" : "LH", color: theme.foreground }]
    }
    return []
}
