import SwiftUI

extension View {
    /// Moves a header drawn by hand clear of the window controls iPadOS lays over an app's top
    /// leading corner. A navigation bar does this for itself; the Work screens have none, and built
    /// with the iOS 27 SDK the controls landed on their Close button, the only way out (#117).
    /// An iPhone has no window controls, and the header stays where it was.
    @ViewBuilder func clearsWindowControls() -> some View {
        if #available(iOS 26, *) { containerCornerOffset(.leading, sizeToFit: true) } else { self }
    }
}
