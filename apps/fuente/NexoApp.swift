import SwiftUI
import WebKit

// App de Nexo para iPhone, iPad y Mac: una ventana a tu "cerebro" (el servidor de Nexo en tu casa).
@main
struct NexoApp: App {
    var body: some Scene {
        WindowGroup { VistaPrincipal() }
    }
}

struct VistaPrincipal: View {
    @AppStorage("direccion") private var direccion = ""
    @State private var editando = false
    @State private var borrador = ""

    var body: some View {
        ZStack(alignment: .topTrailing) {
            if direccion.isEmpty || editando {
                VStack(spacing: 16) {
                    Text("NEXO").font(.system(size: 34, weight: .ultraLight)).kerning(8)
                    Text("Escribe la dirección de tu cerebro Nexo.\nEjemplo: 192.168.1.20  (o la de Tailscale: 100.x.x.x)")
                        .multilineTextAlignment(.center).font(.callout).foregroundColor(.secondary)
                    TextField("IP o nombre", text: $borrador)
                        .textFieldStyle(.roundedBorder).frame(maxWidth: 320)
                        .disableAutocorrection(true)
                    Button("Conectar") {
                        direccion = limpiar(borrador); editando = false
                    }.disabled(limpiar(borrador).isEmpty)
                    if !direccion.isEmpty { Button("Cancelar") { editando = false } }
                }
                .padding()
                .onAppear { borrador = direccion }
            } else {
                PaginaWeb(direccion: direccion)
                Button { borrador = direccion; editando = true } label: {
                    Image(systemName: "gearshape").padding(10).background(Color.gray.opacity(0.35)).clipShape(Circle())
                }.buttonStyle(.plain).padding(8).opacity(0.5)
            }
        }
    }

    private func limpiar(_ t: String) -> String {
        var s = t.trimmingCharacters(in: .whitespacesAndNewlines)
        for p in ["http://", "https://"] where s.lowercased().hasPrefix(p) { s = String(s.dropFirst(p.count)) }
        if let i = s.firstIndex(of: "/") { s = String(s[..<i]) }
        if let i = s.firstIndex(of: ":") { s = String(s[..<i]) }
        return s
    }
}

final class Delegado: NSObject, WKNavigationDelegate, WKUIDelegate {
    let anfitrion: String
    init(anfitrion: String) { self.anfitrion = anfitrion }

    // El servidor de Nexo usa un certificado propio: solo se acepta para TU dirección.
    func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge,
                 completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        if challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
           challenge.protectionSpace.host == anfitrion, let t = challenge.protectionSpace.serverTrust {
            completionHandler(.useCredential, URLCredential(trust: t))
        } else { completionHandler(.performDefaultHandling, nil) }
    }
    @available(iOS 15.0, macOS 12.0, *)
    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(origin.host == anfitrion ? .grant : .deny)
    }
}

func crearWeb(direccion: String, delegado: Delegado) -> WKWebView {
    let cfg = WKWebViewConfiguration()
    #if os(iOS)
    cfg.allowsInlineMediaPlayback = true
    cfg.mediaTypesRequiringUserActionForPlayback = []
    #endif
    let w = WKWebView(frame: .zero, configuration: cfg)
    w.navigationDelegate = delegado
    w.uiDelegate = delegado
    // Nexo por HTTPS (puerto 5152) para que micro y cámara funcionen; si no, cae a HTTP (5151).
    let https = URL(string: "https://\(direccion):5152/")!
    let http = URL(string: "http://\(direccion):5151/")!
    var req = URLRequest(url: https, timeoutInterval: 4)
    req.cachePolicy = .reloadIgnoringLocalCacheData
    URLSession(configuration: .ephemeral, delegate: PruebaCert(anfitrion: direccion), delegateQueue: nil)
        .dataTask(with: req) { _, resp, _ in
            DispatchQueue.main.async { w.load(URLRequest(url: resp != nil ? https : http)) }
        }.resume()
    return w
}

final class PruebaCert: NSObject, URLSessionDelegate {
    let anfitrion: String
    init(anfitrion: String) { self.anfitrion = anfitrion }
    func urlSession(_ s: URLSession, didReceive c: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        if c.protectionSpace.host == anfitrion, let t = c.protectionSpace.serverTrust {
            completionHandler(.useCredential, URLCredential(trust: t))
        } else { completionHandler(.performDefaultHandling, nil) }
    }
}

#if os(iOS)
struct PaginaWeb: UIViewRepresentable {
    let direccion: String
    func makeUIView(context: Context) -> WKWebView { crearWeb(direccion: direccion, delegado: context.coordinator) }
    func updateUIView(_ v: WKWebView, context: Context) {}
    func makeCoordinator() -> Delegado { Delegado(anfitrion: direccion) }
}
#else
struct PaginaWeb: NSViewRepresentable {
    let direccion: String
    func makeNSView(context: Context) -> WKWebView { crearWeb(direccion: direccion, delegado: context.coordinator) }
    func updateNSView(_ v: WKWebView, context: Context) {}
    func makeCoordinator() -> Delegado { Delegado(anfitrion: direccion) }
}
#endif
