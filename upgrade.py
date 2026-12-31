import shutil

EDITS = [
 ("nvm.py", "init_db()\nthreading.Thread(target=expiry_worker, daemon=True).start()",
  "import sys\nimport nodes\nnodes.init(sys.modules[__name__])\n{old}"),
 ("nvm.py", '[LXC, "exec", name, "-t",', '[LXC, "exec", nodes.ref(name), "-t",'),
 ("templates/base.html", "{{ item('admin_vps','hdd-rack','All VPS') }}",
  "{old}\n      {{ item('nodes_page','diagram-3','Nodes') }}"),
 ("templates/login.html", '<i class="bi bi-box-arrow-in-right"></i> Sign in</button>',
  "{old}\n    {% if cfg.allow_register=='1' %}<p><a href=\"{{ url_for('register') }}\">Create an account</a></p>{% endif %}"),
 ("templates/admin_dashboard.html", '<label>Operating system<select name="image">',
  '<label>Node<select name="node">{% for n in node_list() %}<option>{{ n }}</option>{% endfor %}</select></label>\n    {old}'),
 ("templates/settings.html", '<i class="bi bi-check-lg"></i> Save settings</button>\n</form>',
  """{old}
<br><form class="card" method="post" action="{{ url_for('registration_toggle') }}">{{ csrf(csrf_token) }}
  <h3>Registration</h3>
  <label><input type="checkbox" name="allow_register" {{ 'checked' if cfg.allow_register=='1' }}> Allow new users to register</label>
  <button class="btn">Save</button>
</form>"""),
 ("templates/vps_detail.html", "{{ request.host.split(':')[0] }}",
  "{{ node_host(v.id) or request.host.split(':')[0] }}"),
]

files = {}
for path, old, template in EDITS:
    if path not in files:
        with open(path, encoding="utf-8") as f:
            files[path] = f.read()
    new = template.replace("{old}", old)
    if new in files[path]:
        continue
    if old not in files[path]:
        raise SystemExit(f"Could not find the expected text in {path}. Nothing was changed.")
    files[path] = files[path].replace(old, new, 1)

for path, text in files.items():
    shutil.copy(path, path + ".bak")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
print("Upgrade complete")