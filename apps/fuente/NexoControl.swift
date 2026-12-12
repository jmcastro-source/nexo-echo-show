import SwiftUI

// Nexo Control: app para iPhone, iPad y Mac que controla tu casa a través de tu cerebro Nexo.
@main
struct NexoControlApp: App {
    var body: some Scene { WindowGroup { Raiz() } }
}

struct Api {
    let base: String
    func get(_ ruta: String) async -> [String: Any]? { await llamar(ruta, nil) }
    func post(_ ruta: String, _ cuerpo: [String: Any]) async -> [String: Any]? { await llamar(ruta, cuerpo) }
    private func llamar(_ ruta: String, _ cuerpo: [String: Any]?) async -> [String: Any]? {
        guard let url = URL(string: "http://\(base):5151\(ruta)") else { return nil }
        var r = URLRequest(url: url, timeoutInterval: 90)
        if let c = cuerpo {
            r.httpMethod = "POST"; r.setValue("application/json", forHTTPHeaderField: "Content-Type")
            r.httpBody = try? JSONSerialization.data(withJSONObject: c)
        }
        guard let (d, _) = try? await URLSession.shared.data(for: r) else { return nil }
        return (try? JSONSerialization.jsonObject(with: d)) as? [String: Any]
    }
}

struct Raiz: View {
    @AppStorage("direccion") private var direccion = ""
    @State private var borrador = ""
    var body: some View {
        if direccion.isEmpty {
            VStack(spacing: 16) {
                Text("NEXO CONTROL").font(.system(size: 30, weight: .ultraLight)).kerning(6)
                Text("Escribe la dirección de tu cerebro Nexo.\nEjemplo: 192.168.1.20  (o la de Tailscale: 100.x.x.x)")
                    .multilineTextAlignment(.center).foregroundColor(.secondary)
                TextField("IP o nombre", text: $borrador).textFieldStyle(.roundedBorder).frame(maxWidth: 320).disableAutocorrection(true)
                Button("Conectar") { direccion = borrador.trimmingCharacters(in: .whitespaces) }.disabled(borrador.isEmpty)
            }.padding()
        } else {
            TabView {
                Hablar(api: Api(base: direccion)).tabItem { Label("Hablar", systemImage: "bubble.left") }
                Casa(api: Api(base: direccion)).tabItem { Label("Casa", systemImage: "lightbulb") }
                EchoVista(api: Api(base: direccion)).tabItem { Label("Echo", systemImage: "display") }
                Tareas(api: Api(base: direccion)).tabItem { Label("Tareas", systemImage: "checklist") }
                Pantallas(api: Api(base: direccion)).tabItem { Label("Pantallas", systemImage: "tv") }
                Ajustes(direccion: $direccion, api: Api(base: direccion)).tabItem { Label("Ajustes", systemImage: "gearshape") }
            }
        }
    }
}

struct Hablar: View {
    let api: Api
    @State private var texto = ""
    @State private var respuesta = ""
    @State private var ocupado = false
    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Dile algo a Nexo").font(.title2)
            TextField("Escribe aquí…", text: $texto).textFieldStyle(.roundedBorder).onSubmit(enviar)
            Button(ocupado ? "Pensando…" : "Mandar", action: enviar).disabled(ocupado || texto.isEmpty)
            ScrollView { Text(respuesta).frame(maxWidth: .infinity, alignment: .leading) }
            Spacer()
        }.padding()
    }
    func enviar() {
        let t = texto; ocupado = true; respuesta = ""
        Task {
            let j = await api.post("/preguntar", ["texto": t])
            respuesta = (j?["respuesta"] as? String) ?? (j?["error"] as? String) ?? "No pude hablar con Nexo."
            texto = ""; ocupado = false
        }
    }
}

struct Casa: View {
    let api: Api
    @State private var estados: [String: Bool] = [:]
    @State private var aviso = ""
    var body: some View {
        NavigationView {
            List {
                ForEach(estados.keys.sorted(), id: \.self) { n in
                    HStack {
                        Text(n); Spacer()
                        Button(estados[n] == true ? "Apagar" : "Encender") { alternar(n) }
                    }
                }
                if !aviso.isEmpty { Text(aviso).foregroundColor(.secondary) }
            }
            .navigationTitle("Casa")
            .toolbar { Button("Actualizar") { cargar() } }
        }.onAppear(perform: cargar)
    }
    func cargar() {
        Task {
            let j = await api.get("/casa/estado") ?? [:]
            var e: [String: Bool] = [:]
            for (k, v) in j { e[k] = (v as? Bool) ?? false }
            estados = e; aviso = j.isEmpty ? "No pude hablar con el cerebro." : ""
        }
    }
    func alternar(_ n: String) {
        Task {
            let j = await api.post("/casa/toggle", ["nombre": n])
            if let p = j?["prendido"] as? Bool { estados[n] = p }
            aviso = (j?["ok"] as? Bool) == false ? ((j?["info"] as? String) ?? "No se pudo") : ""
        }
    }
}

struct EchoVista: View {
    let api: Api
    @State private var estado = "Mirando el Echo…"
    @State private var aviso = ""
    var body: some View {
        VStack(spacing: 10) {
            Text("Echo Show 5").font(.title2)
            Text(estado).foregroundColor(.secondary)
            Group {
                boton("Home view", "homeview"); boton("Ajustes en el Echo", "ajustes")
                boton("Brillo +", "brillo_mas"); boton("Brillo −", "brillo_menos")
                boton("Volumen +", "vol_mas"); boton("Volumen −", "vol_menos")
                boton("Bluetooth del Echo", "bluetooth"); boton("Abrir Nexo en el Echo", "recargar")
            }
            Text(aviso).foregroundColor(.secondary)
            Spacer()
        }.padding().onAppear(perform: ver)
    }
    func boton(_ t: String, _ a: String) -> some View {
        Button(t) { Task { let j = await api.post("/control/echo", ["accion": a]); aviso = (j?["info"] as? String) ?? ""; ver() } }
            .frame(maxWidth: 320)
    }
    func ver() {
        Task {
            let j = await api.get("/control/estado")
            if (j?["conectado"] as? Bool) != true { estado = "Echo sin conexión" }
            else { estado = (j?["nexo"] as? Bool) == true ? "Nexo activo ✅" : "El Echo está en Android" }
        }
    }
}

struct MacVista: View {
    let api: Api
    @State private var respuesta = ""
    @State private var quiero = ""
    let ordenes = [("Subir volumen", "sube el volumen"), ("Bajar volumen", "baja el volumen"), ("Silenciar", "silencia el mac"),
                   ("Apagar pantalla", "apaga la pantalla del mac"), ("Captura de pantalla", "toma una captura de pantalla"),
                   ("Qué apps hay abiertas", "qué apps tengo abiertas"), ("Pausar música", "pausa la música")]
    var body: some View {
        VStack(spacing: 10) {
            Text("Tu iMac").font(.title2)
            Text("¿Qué quieres hacer en tu iMac?").foregroundColor(.secondary)
            TextField("Ej. busca recetas de arroz y guárdalas", text: $quiero).textFieldStyle(.roundedBorder).frame(maxWidth: 320)
            Button("Hacerlo") { Task { let j = await api.post("/tarea", ["texto": quiero]); respuesta = (j?["ok"] as? Bool) == true ? "Listo, lo está haciendo. Míralo en Tareas." : ((j?["info"] as? String) ?? "No pude"); quiero = "" } }
                .disabled(quiero.count < 4)
            Divider().frame(maxWidth: 320)
            Text("Cosas rápidas").font(.footnote).foregroundColor(.secondary)
            ForEach(ordenes, id: \.0) { o in
                Button(o.0) { Task { let j = await api.post("/preguntar", ["texto": o.1]); respuesta = (j?["respuesta"] as? String) ?? (j?["error"] as? String) ?? "" } }
                    .frame(maxWidth: 320)
            }
            Text(respuesta).foregroundColor(.secondary)
            Spacer()
        }.padding()
    }
}

struct Pantalla: Codable, Identifiable { var id = UUID(); var nombre: String; var url: String }

struct Pantallas: View {
    let api: Api
    @AppStorage("pantallas") private var guardado = "[]"
    @State private var nombre = ""
    @State private var url = ""
    @Environment(\.openURL) private var abrir
    var lista: [Pantalla] { (try? JSONDecoder().decode([Pantalla].self, from: Data(guardado.utf8))) ?? [] }
    func guardar(_ l: [Pantalla]) { guardado = String(data: (try? JSONEncoder().encode(l)) ?? Data("[]".utf8), encoding: .utf8) ?? "[]" }
    var body: some View {
        NavigationView {
            List {
                Section("Mis dispositivos") {
                    NavigationLink(destination: MacVista(api: api)) { Label("iMac", systemImage: "desktopcomputer") }
                }
                Section("Otros aparatos con pantalla (TV, refri…)") {
                    ForEach(lista) { p in
                        Button(p.nombre) { if let u = URL(string: p.url) { abrir(u) } }
                    }.onDelete { i in var l = lista; l.remove(atOffsets: i); guardar(l) }
                }
                Section("Agregar") {
                    TextField("Nombre (ej. TV de la sala)", text: $nombre)
                    TextField("Dirección (ej. http://192.168.1.50:8080)", text: $url).disableAutocorrection(true)
                    Button("Guardar") { guardar(lista + [Pantalla(nombre: nombre, url: url)]); nombre = ""; url = "" }
                        .disabled(nombre.isEmpty || url.isEmpty)
                }
            }.navigationTitle("Pantallas")
        }
    }
}

struct Ajustes: View {
    @Binding var direccion: String
    let api: Api
    @AppStorage("llamarme") private var nombre = ""
    @State private var info = ""
    var body: some View {
        VStack(spacing: 14) {
            Text("Cerebro: \(direccion)")
            Button("Cambiar dirección") { direccion = "" }
            Divider()
            Text("Que Nexo te llame cuando termine una tarea").font(.headline)
            Text("Escribe tu nombre tal como está en Contactos del Mac. Solo llama a esa persona, por FaceTime audio. Déjalo vacío para no recibir llamadas.")
                .font(.footnote).foregroundColor(.secondary).multilineTextAlignment(.center)
            TextField("Tu nombre en Contactos", text: $nombre).textFieldStyle(.roundedBorder).frame(maxWidth: 320)
            Button("Guardar") { Task { let j = await api.post("/llamarme", ["nombre": nombre]); info = (j?["info"] as? String) ?? "No pude guardar" } }
            Button("Probar llamada ahora") { Task { let j = await api.post("/llamarme", ["nombre": nombre, "probar": true]); info = (j?["info"] as? String) ?? "No pude" } }.disabled(nombre.isEmpty)
            Text(info).foregroundColor(.secondary)
            Spacer()
        }.padding()
    }
}

struct Tarea: Identifiable { let id: Int; let texto: String; let estado: String; let resultado: String; let hora: String }

struct Tareas: View {
    let api: Api
    @State private var texto = ""
    @State private var lista: [Tarea] = []
    var body: some View {
        NavigationView {
            List {
                Section("Pídele algo a la computadora") {
                    TextField("Ej. busca recetas de arroz y guárdalas", text: $texto)
                    Button("Mandar tarea") {
                        Task { _ = await api.post("/tarea", ["texto": texto]); texto = ""; cargar() }
                    }.disabled(texto.count < 4)
                }
                Section("Tareas") {
                    ForEach(lista) { t in
                        VStack(alignment: .leading, spacing: 4) {
                            Text("\(t.hora) · \(t.estado == "trabajando" ? "⏳ trabajando" : t.estado == "lista" ? "✅ lista" : "⚠️ falló")").font(.caption)
                            Text(t.texto).font(.headline)
                            if !t.resultado.isEmpty { Text(t.resultado).foregroundColor(.secondary) }
                        }
                    }
                }
            }
            .navigationTitle("Tareas")
            .toolbar { Button("Actualizar") { cargar() } }
        }.onAppear(perform: cargar)
    }
    func cargar() {
        Task {
            let j = await api.get("/tareas")
            let arr = (j?["tareas"] as? [[String: Any]]) ?? []
            lista = arr.map { Tarea(id: ($0["id"] as? Int) ?? 0, texto: ($0["texto"] as? String) ?? "", estado: ($0["estado"] as? String) ?? "", resultado: ($0["resultado"] as? String) ?? "", hora: ($0["hora"] as? String) ?? "") }
        }
    }
}
