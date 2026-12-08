/* Single source of truth for the map layout and every scenario.
   Each scenario step mirrors what the daemon code does (internal/*.hpp, main.cpp, nginx/server.sh). */
window.CS = window.CS || {};

CS.REPO = "https://github.com/NirjharDebnath/CryoSpawn/blob/main/";

/* Nodes on the live map (centre x/y in a 1200 x 760 viewBox). c = accent colour token. */
CS.NODES = {
  browser: { x: 95,  y: 100, label: "Browser",       sub: "cryo-<hex>.cryo",  icon: "bi-globe2",          c: "--ice"  },
  ssh:     { x: 95,  y: 230, label: "SSH client",    sub: "nc -U socket",     icon: "bi-terminal",        c: "--ice"  },
  dash:    { x: 95,  y: 360, label: "Dashboard",     sub: "Flask :8080 · curl",        icon: "bi-window-sidebar",  c: "--ice"  },
  nginx:   { x: 310, y: 100, label: "Nginx",         sub: "host routing · :80",  icon: "bi-signpost-split",  c: "--ice", lamp: true },
  uds:     { x: 500, y: 100, label: "Unix sockets",  sub: "/tmp/*.sock",      icon: "bi-plug",            c: "--ice", lamp: true },
  ghost:   { x: 690, y: 100, label: "Ghost Proxy",   sub: "proxy.hpp",        icon: "bi-shuffle",         c: "--wake", lamp: true },
  api:     { x: 310, y: 300, label: "REST API",      sub: ":9090 · main.cpp", icon: "bi-braces",          c: "--ice", lamp: true },
  mgr:     { x: 520, y: 300, w: 150, label: "VMManager", sub: "orchestrator.hpp", icon: "bi-cpu",         c: "--ice" },
  db:      { x: 310, y: 450, label: "SQLite",        sub: "cryospawn.db",     icon: "bi-database",        c: "--disk" },
  reaper:  { x: 510, y: 450, w: 165, label: "Reaper thread", sub: "waitpid() · 1 s", icon: "bi-recycle",  c: "--wake", lamp: true },
  nf:      { x: 700, y: 580, label: "Netfilter",     sub: "iptables · NAT",   icon: "bi-shield-lock",     c: "--net", lamp: true },
  tap0:    { x: 838, y: 240, w: 140, label: "cryo-<hex>", sub: "172.16.0.1/30",    icon: "bi-ethernet",        c: "--net"  },
  tap1:    { x: 838, y: 430, w: 140, label: "cryo-<hex>", sub: "172.16.0.5/30",    icon: "bi-ethernet",        c: "--net"  },
  vm0:     { x: 1000, y: 240, w: 150, h: 120, vm: 0, label: "VM 0", icon: "bi-pc-display", c: "--run" },
  vm1:     { x: 1000, y: 430, w: 150, h: 120, vm: 1, label: "VM 1", icon: "bi-pc-display", c: "--run" },
  tpl:     { x: 360, y: 700, label: "Golden images", sub: "rootfs · kernel", icon: "bi-box-seam",     c: "--disk" },
  vols:    { x: 590, y: 700, label: "volumes/",      sub: "vol_N.ext4",       icon: "bi-hdd-stack",       c: "--disk" },
  inst:    { x: 870, y: 700, w: 175, label: "instances/", sub: "disk · snapshots", icon: "bi-device-hdd",  c: "--disk" },
  inet:    { x: 1190, y: 580, label: "Internet",     sub: "default iface",    icon: "bi-cloud",           c: "--ice"  }
};

/* Order used for actor columns in the sequence diagrams. */
CS.ACTOR_ORDER = ["browser", "ssh", "dash", "nginx", "uds", "ghost", "api", "mgr", "reaper", "db",
  "nf", "inet", "tap0", "tap1", "vm0", "vm1", "tpl", "inst", "vols"];

/* Connectors. from/to give the direction of a forward packet. */
CS.EDGES = {
  "e-br-ng":    { from: "browser", to: "nginx", d: "M170,100 L235,100" },
  "e-ng-uds":   { from: "nginx", to: "uds",     d: "M385,100 L425,100" },
  "e-uds-gh":   { from: "uds", to: "ghost",     d: "M575,100 L615,100" },
  "e-ssh-uds":  { from: "ssh", to: "uds",       d: "M170,230 C300,230 470,230 470,130", label: "nc -U", lx: 260, ly: 222 },
  "e-gh-tap0":  { from: "ghost", to: "tap0",    d: "M765,100 C830,100 838,140 838,210", label: "TCP :80/:22/:443", lx: 840, ly: 88 },
  "e-gh-tap1":  { from: "ghost", to: "tap1",    d: "M720,130 C720,330 730,415 768,415" },
  "e-gh-mgr":   { from: "ghost", to: "mgr",     d: "M630,130 C630,210 560,220 560,270", label: "wake_fn", lx: 675, ly: 222 },
  "e-api-gh":   { from: "api", to: "ghost",     d: "M350,270 C350,170 650,170 660,130", label: "spawn listener", lx: 500, ly: 160 },
  "e-dash-api": { from: "dash", to: "api",      d: "M170,360 C205,360 200,300 235,300", label: "via Flask", lx: 188, ly: 322 },
  "e-api-mgr":  { from: "api", to: "mgr",       d: "M385,300 L445,300" },
  "e-mgr-db":   { from: "mgr", to: "db",        d: "M470,328 L360,425" },
  "e-mgr-reaper": { from: "mgr", to: "reaper",  d: "M520,328 L520,425" },
  "e-reaper-db":  { from: "reaper", to: "db",   d: "M435,450 L385,450" },
  "e-mgr-vm0":  { from: "mgr", to: "vm0",       d: "M595,300 C700,330 850,320 925,290", label: "fork · API socket", lx: 700, ly: 308 },
  "e-mgr-vm1":  { from: "mgr", to: "vm1",       d: "M595,315 C720,370 850,360 925,390" },
  "e-mgr-nf":   { from: "mgr", to: "nf",        d: "M575,328 C575,400 690,440 690,550" },
  "e-mgr-vols": { from: "mgr", to: "vols",      d: "M595,322 C605,330 605,340 605,360 L605,670" },
  "e-tap0-vm0": { from: "tap0", to: "vm0",      d: "M908,240 L925,240" },
  "e-tap1-vm1": { from: "tap1", to: "vm1",      d: "M908,430 L925,430" },
  "e-nf-tap0":  { from: "nf", to: "tap0",       d: "M755,550 L755,262 Q755,250 768,250" },
  "e-nf-tap1":  { from: "nf", to: "tap1",       d: "M770,550 C790,520 838,500 838,460" },
  "e-nf-inet":  { from: "nf", to: "inet",       d: "M775,580 L1115,580", label: "MASQUERADE", lx: 945, ly: 572 },
  "e-link":     { from: "vm0", to: "vm1",       d: "M1000,300 L1000,370" },
  "e-vm0-inst": { from: "vm0", to: "inst",      d: "M1075,260 L1085,260 L1085,700 L958,700" },
  "e-vm1-inst": { from: "vm1", to: "inst",      d: "M950,490 L950,670" },
  "e-vols-vm1": { from: "vols", to: "vm1",      d: "M665,690 C760,650 880,560 925,470", label: "extra drive", lx: 760, ly: 668 },
  "e-tpl-inst": { from: "tpl", to: "inst",      d: "M360,730 L360,760 L870,760 L870,730", label: "copy golden rootfs", lx: 615, ly: 752 }
};

/* Packet colour by edge, unless a step overrides it. */
CS.edgeColor = function (id) {
  if (/inst|vols|tpl|db/.test(id)) return "--disk";
  if (/nf|link|inet/.test(id)) return "--net";
  if (/gh-mgr/.test(id)) return "--wake";
  return "--ice";
};

/* World state shown on the map. */
CS.BASE_WORLD = {
  ready: { api: true, nf: true, reaper: true },
  vm:   ["absent", "absent"],
  tap:  [false, false],
  sock: [false, false],
  disk: [false, false],
  snap: [false, false],
  link: false,
  volExists: false,
  vol: -1
};

CS.world = function (patch) {
  const w = JSON.parse(JSON.stringify(CS.BASE_WORLD));
  return CS.patchWorld(w, patch || {});
};
CS.patchWorld = function (w, p) {
  for (const k in p) {
    const v = p[k];
    if (v && typeof v === "object" && !Array.isArray(v)) {
      for (const i in v) w[k][i] = v[i];
    } else {
      w[k] = v;
    }
  }
  return w;
};

/* One live VM with everything a running VM owns. */
const RUN0 = { vm: { 0: "running" }, tap: { 0: true }, sock: { 0: true }, disk: { 0: true } };
const RUN01 = { vm: { 0: "running", 1: "running" }, tap: { 0: true, 1: true }, sock: { 0: true, 1: true }, disk: { 0: true, 1: true } };

/* Step fields:
   t    text            ref  code reference
   p    packet groups (parallel); a group is an edge id or an array (chain).
        "-id" sends the packet backwards. {e, stop, deny} stops part-way (blocked).
   f    nodes to highlight during the step
   s    world patch applied when the step ends */
CS.SCENARIOS = [
  {
    id: "startup", group: "Lifecycle", title: "Daemon startup & recovery", icon: "bi-power", c: "--ice",
    trigger: "sudo ./cryospawn",
    summary: "Before any request is served, the daemon builds the firewall baseline, re-adopts VMs that are still alive, cleans up the ones that are not, and restarts their sockets.",
    setup: { ready: { api: false, nf: false, reaper: false }, vm: { 0: "running", 1: "dead" }, tap: { 0: true, 1: true }, disk: { 0: true, 1: true } },
    steps: [
      { t: "VMManager() starts and finds the default network interface with ip route show default.", ref: "network.hpp · get_default_interface()", f: ["mgr"] },
      { t: "Firewall baseline: ip_forward=1, MASQUERADE out of that interface, allow RELATED/ESTABLISHED and DNAT-marked cryo-to-cryo traffic, DROP other cryo-to-cryo traffic destined for 172.16.0.0/16, REJECT forwarding to 192.168.0.0/16 and 10.0.0.0/8, and REJECT new INPUT from cryo interfaces.", ref: "network.hpp · init_cryo_firewall_baseline()", p: ["e-mgr-nf"], s: { ready: { nf: true } } },
      { t: "Create the instances/ and volumes/ directories if they are missing.", ref: "orchestrator.hpp · VMManager()", p: ["e-mgr-vols"], f: ["inst", "vols"] },
      { t: "reconcile_state() reads every row of the vms table.", ref: "orchestrator.hpp · reconcile_state()", p: ["-e-mgr-db"] },
      { t: "VM 0: kill(pid, 0) succeeds, so the still-running Firecracker process is adopted back into memory.", ref: "orchestrator.hpp · reconcile_state()", p: ["e-mgr-vm0"], f: ["vm0"] },
      { t: "VM 1: its PID is gone, so the stale entry is cleaned up: TAP removed, disk and snapshot files deleted, socket files unlinked, DB row deleted.", ref: "orchestrator.hpp · cleanup_vm_resources()", p: [["e-mgr-nf", "e-nf-tap1"], "e-mgr-vm1", "e-mgr-db"], s: { vm: { 1: "absent" }, tap: { 1: false }, disk: { 1: false } } },
      { t: "start_reaper() launches a background thread that polls waitpid() every second.", ref: "orchestrator.hpp · start_reaper()", p: ["e-mgr-reaper"], s: { ready: { reaper: true } } },
      { t: "register_routes() restores a Ghost Proxy listener for each exposed port of every adopted VM.", ref: "server.hpp · register_routes()", p: ["e-api-gh"], s: { sock: { 0: true } } },
      { t: "The HTTP server binds 127.0.0.1:9090 and serves the REST API only. The Flask frontend (python frontend/app.py) is a separate process that serves the dashboard on :8080.", ref: "main.cpp · svr.listen()", f: ["api"], s: { ready: { api: true } } }
    ]
  },
  {
    id: "create", group: "Lifecycle", title: "Create a MicroVM", icon: "bi-plus-circle", c: "--run",
    trigger: "POST /api/vms",
    summary: "Flask checks the login session and forwards the request. The request handler prepares the slot, network and process, replies right away, and a background thread then configures Firecracker and boots the guest.",
    setup: {},
    steps: [
      { t: "The dashboard sends POST /api/vms with name, vcpus, mem_mib, expose_ssh/http/https, project and rootfs_gb (default 3). Flask checks the session and forwards it to :9090 with X-User-ID and X-Role headers.", ref: "main.cpp · POST /api/vms", p: ["e-dash-api"] },
      { t: "create_vm() takes the lock and asks SQLite for the next free slot: slot 0.", ref: "database.hpp · get_next_free_slot()", p: [["e-api-mgr", "e-mgr-db", "-e-mgr-db"]] },
      { t: "Slot math: base = slot × 4 → host 172.16.0.1, guest 172.16.0.2, MAC 06:00:AC:10:00:02. A random UUID (say vm-da05a06c) names the TAP cryo-da05a06c and API socket /tmp/cryo-da05a06c.socket.", ref: "orchestrator.hpp · create_vm()", f: ["mgr"] },
      { t: "setup_cryo_network(): ip tuntap add cryo-da05a06c, ip addr add 172.16.0.1/30, link up, FORWARD TAP → internet ACCEPT.", ref: "network.hpp · setup_cryo_network()", p: [["e-mgr-nf", "e-nf-tap0"]], s: { tap: { 0: true } } },
      { t: "fork() + execlp firecracker --api-sock /tmp/cryo-da05a06c.socket. The child calls setsid() and sends stdio to /dev/null.", ref: "orchestrator.hpp · create_vm()", p: ["e-mgr-vm0"], s: { vm: { 0: "booting" } } },
      { t: "db.insert_vm() records slot 0 with its UUID, name and status booting.", ref: "database.hpp · insert_vm()", p: ["e-mgr-db"] },
      { t: "The handler starts one Ghost Proxy thread per exposed port and replies {id, uuid, name, ip, status: booting}.", ref: "main.cpp · POST /api/vms", p: ["e-api-gh", "-e-dash-api"], s: { sock: { 0: true } } },
      { t: "configure_and_start() runs on a detached thread: it waits for the API socket, then PUT /boot-source with the kernel and ip= boot args.", ref: "orchestrator.hpp · configure_and_start()", p: ["e-mgr-vm0"] },
      { t: "First boot only: copy the golden rootfs to instances/cryo-da05a06c_rootfs.ext4. If rootfs_gb ≥ 3: truncate, e2fsck, resize2fs.", ref: "orchestrator.hpp · configure_and_start()", p: ["e-tpl-inst"], s: { disk: { 0: true } } },
      { t: "PUT /drives/rootfs points at the instance disk. PUT /drives/vol_N runs for every volume attached to this slot.", ref: "orchestrator.hpp · configure_and_start()", p: ["-e-vm0-inst"] },
      { t: "PUT /network-interfaces/eth0 binds the guest NIC (with its MAC) to the VM's TAP.", ref: "orchestrator.hpp · configure_and_start()", p: ["e-tap0-vm0"] },
      { t: "PUT /machine-config (vCPUs, RAM), then PUT /actions InstanceStart. Status becomes running in memory and SQLite.", ref: "orchestrator.hpp · configure_and_start()", p: ["e-mgr-vm0", "e-mgr-db"], s: { vm: { 0: "running" } } }
    ]
  },
  {
    id: "hibernate", group: "Lifecycle", title: "Hibernate (freeze to disk)", icon: "bi-snow", c: "--sleep",
    trigger: "POST /api/vms/vm-da05a06c/hibernate",
    summary: "The VM is paused, its CPU state and RAM are written to two files, and the Firecracker process is killed. Network, disk and sockets stay in place.",
    setup: RUN0,
    steps: [
      { t: "The dashboard sends POST /api/vms/vm-da05a06c/hibernate. The handler maps the UUID to slot 0 and checks ownership.", ref: "main.cpp · POST /api/vms/:id/hibernate", p: ["e-dash-api"] },
      { t: "hibernate_vm(slot 0) checks under the manager lock that the VM is running; it then pauses Firecracker and writes snapshot files.", ref: "orchestrator.hpp · hibernate_vm()", p: ["e-api-mgr"] },
      { t: "PATCH /vm {state: Paused}: the guest's vCPUs stop.", ref: "orchestrator.hpp · hibernate_vm()", p: ["e-mgr-vm0"], s: { vm: { 0: "paused" } } },
      { t: "PUT /snapshot/create (Full): CPU and device state go to cryo-da05a06c_state.snap, guest RAM to cryo-da05a06c_mem.ram.", ref: "orchestrator.hpp · hibernate_vm()", p: ["e-vm0-inst"], s: { snap: { 0: true } } },
      { t: "Status is set to hibernated in memory and SQLite before the kill, so the Reaper keeps the files.", ref: "orchestrator.hpp · hibernate_vm()", p: ["e-mgr-db"] },
      { t: "kill(pid, SIGKILL): the Firecracker process is gone, so the VM uses no host CPU or RAM.", ref: "orchestrator.hpp · hibernate_vm()", p: ["e-mgr-vm0"], s: { vm: { 0: "hibernated" } } },
      { t: "Reaper: waitpid() reports the exit. Status is hibernated, so it only clears the PID. TAP, disk, snapshot and sockets stay.", ref: "orchestrator.hpp · start_reaper()", p: ["e-mgr-reaper"] },
      { t: "The API replies {status: hibernated}.", ref: "main.cpp", p: ["-e-dash-api"] }
    ]
  },
  {
    id: "wake", group: "Lifecycle", title: "Auto-wake on HTTP traffic", icon: "bi-lightning-charge", c: "--wake",
    trigger: "GET http://cryo-da05a06c.cryo",
    summary: "A request to a sleeping VM is caught by its Ghost Proxy, which restores the VM from the snapshot and then forwards the request.",
    setup: Object.assign({}, RUN0, { vm: { 0: "hibernated" }, snap: { 0: true } }),
    steps: [
      { t: "The browser resolves cryo-da05a06c.example.com through DNS (or a local hosts entry) and sends GET to Nginx on port 80.", ref: "docs/DNS.md · VM hostname format", p: ["e-br-ng"] },
      { t: "The Nginx helper accepts cryo-<8 lowercase hex>.<domain> (and legacy vm<number>.cryo) hostnames, then routes the VM hostname to /tmp/cryo-da05a06c_80.sock.", ref: "nginx/server.sh", p: ["e-ng-uds"] },
      { t: "The Ghost Proxy accept()s the connection and starts a handle_proxy_client thread.", ref: "proxy.hpp · run_ghost_proxy()", p: ["e-uds-gh"] },
      { t: "status_fn reports hibernated, so wake_fn calls wake_vm(slot 0).", ref: "proxy.hpp · handle_proxy_client()", p: ["e-gh-mgr"] },
      { t: "wake_vm marks the VM waking before it forks a fresh Firecracker on /tmp/cryo-da05a06c.socket.", ref: "orchestrator.hpp · wake_vm()", p: ["e-mgr-db", "e-mgr-vm0"], s: { vm: { 0: "waking" } } },
      { t: "PUT /snapshot/load restores CPU state and memory from the snapshot files.", ref: "orchestrator.hpp · wake_vm()", p: ["-e-vm0-inst"] },
      { t: "PATCH /vm {state: Resumed}. Status becomes running.", ref: "orchestrator.hpp · wake_vm()", p: ["e-mgr-vm0", "e-mgr-db"], s: { vm: { 0: "running" } } },
      { t: "The Ghost Proxy waits 500 ms, then connect()s to 172.16.0.2:80, retrying every 200 ms up to 50 times.", ref: "proxy.hpp · handle_proxy_client()", p: [["e-gh-tap0", "e-tap0-vm0"]] },
      { t: "Two relay_half() calls pipe bytes in both directions and propagate half-closes. The response travels back along the same path.", ref: "proxy.hpp · relay_half()", p: [["-e-tap0-vm0", "-e-gh-tap0", "-e-uds-gh", "-e-ng-uds", "-e-br-ng"]] }
    ]
  },
  {
    id: "restart", group: "Lifecycle", title: "Restart a VM", icon: "bi-arrow-repeat", c: "--wake",
    trigger: "POST /api/vms/vm-da05a06c/restart",
    summary: "reboot_vm() replaces the Firecracker process but keeps the TAP, the disk and the UUID.",
    note: "Attaching or detaching a volume on a running VM goes through the same reboot_vm() path.",
    setup: RUN0,
    steps: [
      { t: "The dashboard sends POST /api/vms/vm-da05a06c/restart. The handler maps the UUID to slot 0 and checks ownership.", ref: "main.cpp · POST /api/vms/:uuid/restart", p: ["e-dash-api"] },
      { t: "reboot_vm(0): status restarting (tells the Reaper to keep resources), then SIGKILL.", ref: "orchestrator.hpp · reboot_vm()", p: [["e-api-mgr", "e-mgr-vm0"]], s: { vm: { 0: "restarting" } } },
      { t: "Reaper sees status restarting: keeps TAP and disk, only clears the PID.", ref: "orchestrator.hpp · start_reaper()", p: ["e-mgr-reaper"] },
      { t: "Unlink the old API socket and fork a new Firecracker on it. Status booting.", ref: "orchestrator.hpp · reboot_vm()", p: ["e-mgr-vm0", "e-mgr-db"], s: { vm: { 0: "booting" } } },
      { t: "configure_and_start(): the instance disk already exists, so there is no copy. Drives, NIC, machine config, InstanceStart → running.", ref: "orchestrator.hpp · configure_and_start()", p: ["-e-vm0-inst", "e-tap0-vm0"], s: { vm: { 0: "running" } } },
      { t: "The API replies {status: restarting}.", ref: "main.cpp", p: ["-e-dash-api"] }
    ]
  },
  {
    id: "destroy", group: "Lifecycle", title: "Destroy a VM", icon: "bi-trash3", c: "--deny",
    trigger: "DELETE /api/vms/vm-da05a06c",
    summary: "The process is killed and the Reaper removes everything the VM owned: links, TAP, files, sockets and its database row.",
    note: "A hibernated VM has no process to kill, so terminate_vm() calls cleanup_vm_resources() directly.",
    setup: Object.assign({}, RUN01, { link: true, snap: { 0: true } }),
    steps: [
      { t: "The dashboard sends DELETE /api/vms/vm-da05a06c.", ref: "main.cpp · DELETE /api/vms/:id", p: ["e-dash-api"] },
      { t: "terminate_vm(slot 0): the Firecracker PID is alive, so it gets SIGKILL.", ref: "orchestrator.hpp · terminate_vm()", p: [["e-api-mgr", "e-mgr-vm0"]], s: { vm: { 0: "dead" } } },
      { t: "Reaper: waitpid() sees the exit. Status is not hibernated or restarting, so it runs cleanup_vm_resources().", ref: "orchestrator.hpp · start_reaper()", p: ["e-mgr-reaper"] },
      { t: "For each link: unlink_taps(tap0, tap1) deletes the FORWARD and MASQUERADE rules.", ref: "network.hpp · unlink_taps()", p: ["e-mgr-nf"], s: { link: false } },
      { t: "teardown_cryo_network(): ip link set cryo-da05a06c down, ip tuntap del cryo-da05a06c.", ref: "network.hpp · teardown_cryo_network()", p: [["e-mgr-nf", "e-nf-tap0"]], s: { tap: { 0: false } } },
      { t: "Delete /tmp/cryo-da05a06c.socket, cryo-da05a06c_rootfs.ext4, _state.snap and _mem.ram.", ref: "orchestrator.hpp · cleanup_vm_resources()", p: ["e-vm0-inst"], s: { disk: { 0: false }, snap: { 0: false } } },
      { t: "Unlink /tmp/cryo-da05a06c_22.sock, _80.sock and _443.sock.", ref: "orchestrator.hpp · cleanup_vm_resources()", f: ["uds"], s: { sock: { 0: false } } },
      { t: "db.remove_vm(0) deletes the row. The HTTP handler also calls it and replies {status: deleted}.", ref: "database.hpp · remove_vm()", p: ["e-reaper-db", "-e-dash-api"], s: { vm: { 0: "absent" } } }
    ]
  },
  {
    id: "crash", group: "Lifecycle", title: "Crash cleanup by the Reaper", icon: "bi-exclamation-octagon", c: "--deny",
    trigger: "Firecracker exits on its own",
    summary: "Nobody has to call the API: the Reaper notices a dead process and frees its resources.",
    setup: RUN01,
    steps: [
      { t: "The Firecracker process for VM 1 exits unexpectedly.", ref: "", f: ["vm1"], s: { vm: { 1: "dead" } } },
      { t: "Reaper: waitpid() reports the tracked Firecracker child has exited. Status is running, so the VM is treated as dead.", ref: "orchestrator.hpp · start_reaper()", p: ["e-mgr-reaper"] },
      { t: "Adopted VMs (not children of this daemon) are checked with kill(pid, 0) in the same 2-second loop.", ref: "orchestrator.hpp · start_reaper()", f: ["reaper"] },
      { t: "cleanup_vm_resources(): remove links, delete its TAP, delete disk and snapshot files and sockets, delete the DB row.", ref: "orchestrator.hpp · cleanup_vm_resources()", p: [["e-mgr-nf", "e-nf-tap1"], "e-vm1-inst", "e-reaper-db"], s: { vm: { 1: "absent" }, tap: { 1: false }, disk: { 1: false }, sock: { 1: false } } }
    ]
  },
  {
    id: "ssh", group: "Access", title: "SSH through a Unix socket", icon: "bi-terminal", c: "--ice",
    trigger: "ssh -o ProxyCommand=\"nc -U /tmp/cryo-da05a06c_22.sock\" root@localhost",
    summary: "SSH reaches the guest without any host TCP port: netcat talks to the socket and the Ghost Proxy relays to port 22.",
    note: "If the VM were hibernated, the Ghost Proxy would wake it first, exactly as in the HTTP auto-wake flow.",
    setup: RUN0,
    steps: [
      { t: "ssh runs nc -U, which connects to the VM's port-22 Unix socket. No host TCP port is opened.", ref: "DESIGN.md · SSH via ProxyCommand", p: ["e-ssh-uds"] },
      { t: "The Ghost Proxy accept()s. status_fn is false (the VM is running), so no wake is needed.", ref: "proxy.hpp · handle_proxy_client()", p: ["e-uds-gh"] },
      { t: "connect() to 172.16.0.2:22 through the VM's TAP.", ref: "proxy.hpp · handle_proxy_client()", p: [["e-gh-tap0", "e-tap0-vm0"]] },
      { t: "Two relay_half() calls pipe the SSH session both ways and propagate half-closes.", ref: "proxy.hpp · relay_half()", p: [["-e-tap0-vm0", "-e-gh-tap0", "-e-uds-gh", "-e-ssh-uds"]] }
    ]
  },
  {
    id: "ports", group: "Access", title: "Expose or hide ports", icon: "bi-toggles", c: "--ice",
    trigger: "PATCH /api/vms/vm-da05a06c/ports",
    summary: "Turning a port on starts a socket listener; turning it off closes it and removes the socket file.",
    setup: Object.assign({}, RUN0, { sock: { 0: false } }),
    steps: [
      { t: "The dashboard sends PATCH /api/vms/vm-da05a06c/ports with ssh_exposed, http_exposed and https_exposed.", ref: "main.cpp · PATCH /api/vms/:id/ports", p: ["e-dash-api"] },
      { t: "update_vm_ports() updates memory and SQLite.", ref: "orchestrator.hpp · update_vm_ports()", p: [["e-api-mgr", "e-mgr-db"]] },
      { t: "Each port turned on without a listener gets run_ghost_proxy(): bind /tmp/cryo-da05a06c_<port>.sock, chmod 0666 so Nginx can use it.", ref: "proxy.hpp · run_ghost_proxy()", p: ["e-api-gh"], s: { sock: { 0: true } } },
      { t: "Each port turned off runs stop_ghost_proxy(): shutdown and close the listening fd, then unlink the socket file.", ref: "proxy.hpp · stop_ghost_proxy()", f: ["uds", "ghost"] },
      { t: "The API replies {status: ports updated}.", ref: "main.cpp", p: ["-e-dash-api"] }
    ]
  },
  {
    id: "poll", group: "Access", title: "Dashboard refresh", icon: "bi-arrow-clockwise", c: "--ice",
    trigger: "every 2 s (app.js)",
    summary: "The dashboard keeps itself current by polling three read endpoints.",
    setup: RUN01,
    steps: [
      { t: "app.js fetches /api/vms, /api/links and /api/volumes in parallel. Flask checks the session on each call and adds X-User-ID and X-Role.", ref: "frontend/ui/app.js · fetchData()", p: ["e-dash-api"] },
      { t: "/api/vms lists the VMs held in VMManager memory (an admin sees all, other users only their own).", ref: "orchestrator.hpp · list_vms()", p: ["e-api-mgr"] },
      { t: "/api/links and /api/volumes are read from SQLite.", ref: "database.hpp", p: [["e-api-mgr", "e-mgr-db", "-e-mgr-db"]] },
      { t: "JSON comes back and the cards, links and volume list are redrawn.", ref: "frontend/ui/app.js", p: ["-e-dash-api"] }
    ]
  },
  {
    id: "internet", group: "Network", title: "Outbound internet (NAT)", icon: "bi-globe", c: "--net",
    trigger: "VM 0 → 8.8.8.8",
    summary: "Each VM reaches the internet through its own TAP, kernel forwarding and NAT masquerade.",
    setup: RUN0,
    steps: [
      { t: "The guest sends a packet to its default gateway 172.16.0.1 (set by the ip= kernel boot argument).", ref: "orchestrator.hpp · configure_and_start()", p: ["-e-tap0-vm0"] },
      { t: "ip_forward=1 and FORWARD -i cryo-<hex> -o <iface> ACCEPT let it leave the TAP.", ref: "network.hpp · setup_cryo_network()", p: ["-e-nf-tap0"] },
      { t: "POSTROUTING MASQUERADE rewrites the source to the host's address.", ref: "network.hpp · init_cryo_firewall_baseline()", p: ["e-nf-inet"] },
      { t: "Replies match RELATED,ESTABLISHED, are translated back, and are forwarded to 172.16.0.2.", ref: "network.hpp", p: [["-e-nf-inet", "e-nf-tap0", "e-tap0-vm0"]] }
    ]
  },
  {
    id: "link", group: "Network", title: "Isolation, then linking", icon: "bi-link-45deg", c: "--run",
    trigger: "POST /api/links {vm1_id, vm2_id} (UUIDs)",
    summary: "VMs cannot see each other by default. A link inserts four rules for VMs with the same owner; cross-project links additionally require both VMs to opt in.",
    setup: RUN01,
    steps: [
      { t: "VM 0 tries to reach VM 1. The baseline rule FORWARD -i cryo+ -o cryo+ -d 172.16.0.0/16 -j DROP blocks it.", ref: "network.hpp · init_cryo_firewall_baseline()", p: [{ e: "e-link", stop: 0.5, deny: true }] },
      { t: "The dashboard sends POST /api/links with the two VM UUIDs.", ref: "main.cpp · POST /api/links", p: ["e-dash-api"] },
      { t: "The API requires both VMs to share an owner. They must share a project, or both must have allow_interproject_routing enabled; cross-owner links are denied.", ref: "server.hpp · POST /api/links; orchestrator.hpp · link_microvms()", p: ["e-api-mgr"] },
      { t: "db.add_link() stores the ordered pair (INSERT OR IGNORE).", ref: "database.hpp · add_link()", p: ["e-mgr-db"] },
      { t: "link_taps(): FORWARD tap0 ⇄ tap1 ACCEPT and nat POSTROUTING MASQUERADE -o tap0 / -o tap1, all inserted at position 1.", ref: "network.hpp · link_taps()", p: ["e-mgr-nf"], s: { link: true } },
      { t: "VM 0 and VM 1 can now talk in both directions.", ref: "", p: [["e-link", "-e-link"]] }
    ]
  },
  {
    id: "unlink", group: "Network", title: "Unlink VMs", icon: "bi-scissors", c: "--deny",
    trigger: "DELETE /api/links/:uuid1/:uuid2",
    summary: "Removing the link deletes the same four rules, and the baseline DROP applies again.",
    setup: Object.assign({}, RUN01, { link: true }),
    steps: [
      { t: "The dashboard sends DELETE /api/links/vm-da05a06c/vm-1b2c3d4e.", ref: "main.cpp · DELETE /api/links/:a/:b", p: ["e-dash-api"] },
      { t: "unlink_microvms() removes the row from network_links.", ref: "database.hpp · remove_link()", p: [["e-api-mgr", "e-mgr-db"]] },
      { t: "unlink_taps(): iptables -D removes both FORWARD and both MASQUERADE rules.", ref: "network.hpp · unlink_taps()", p: ["e-mgr-nf"], s: { link: false } },
      { t: "Traffic between the two VMs is dropped again.", ref: "", p: [{ e: "e-link", stop: 0.5, deny: true }] }
    ]
  },
  {
    id: "volume", group: "Storage", title: "Create & attach a volume", icon: "bi-hdd-stack", c: "--disk",
    trigger: "POST /api/volumes → POST /api/volumes/1/attach",
    summary: "A volume is a plain ext4 file. Attaching it to a running VM reboots the VM so Firecracker can add the drive.",
    note: "Detach is the same in reverse (attached_vm_id = -1, reboot if running). Deleting a volume unlinks its file and its row. Attach/detach only reboot VMs whose status is running.",
    setup: RUN01,
    steps: [
      { t: "The dashboard sends POST /api/volumes {name, size_gb}.", ref: "main.cpp · POST /api/volumes", p: ["e-dash-api"] },
      { t: "create_volume(): db.insert_volume() returns the new id (1).", ref: "orchestrator.hpp · create_volume()", p: [["e-api-mgr", "e-mgr-db"]] },
      { t: "truncate -s <size>G volumes/vol_1.ext4, then mkfs.ext4.", ref: "orchestrator.hpp · create_volume()", p: ["e-mgr-vols"], s: { volExists: true } },
      { t: "POST /api/volumes/1/attach {vm_id: 'vm-1b2c3d4e'} maps the UUID to slot 1 and sets attached_vm_id in SQLite.", ref: "main.cpp · POST /api/volumes/:id/attach", p: [["e-dash-api", "e-api-mgr", "e-mgr-db"]], s: { vol: 1 } },
      { t: "VM 1 is running, so reboot_vm(1): status restarting, SIGKILL.", ref: "orchestrator.hpp · reboot_vm()", p: ["e-mgr-vm1"], s: { vm: { 1: "restarting" } } },
      { t: "Reaper sees restarting: keeps TAP and disk, only clears the PID.", ref: "orchestrator.hpp · start_reaper()", p: ["e-mgr-reaper"] },
      { t: "Fork a new Firecracker on the same API socket. Status booting.", ref: "orchestrator.hpp · reboot_vm()", p: ["e-mgr-vm1"], s: { vm: { 1: "booting" } } },
      { t: "configure_and_start(): the instance disk already exists (no copy). PUT /drives/rootfs.", ref: "orchestrator.hpp · configure_and_start()", p: ["-e-vm1-inst"] },
      { t: "PUT /drives/vol_1 adds volumes/vol_1.ext4 as an extra drive.", ref: "orchestrator.hpp · configure_and_start()", p: ["e-vols-vm1"] },
      { t: "Network interface, machine config, InstanceStart → running with the volume attached.", ref: "orchestrator.hpp · configure_and_start()", p: ["e-tap1-vm1", "e-mgr-vm1"], s: { vm: { 1: "running" } } }
    ]
  }
];

CS.TOUR = ["startup", "create", "internet", "hibernate", "wake", "ssh", "link", "volume", "destroy"];

CS.byId = function (id) { return CS.SCENARIOS.find(s => s.id === id); };
