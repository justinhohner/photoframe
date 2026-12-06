# ABOUTME: Builds guest startup data from a single-job registration and service definition.
# ABOUTME: Excludes host credentials and starts only the dedicated guest runner service.
{
  write_files: [
    {path: "/run/photoframe-jit", owner: "photoframe-build:photoframe-build", permissions: "0600", content: $registration[0].encoded_jit_config},
    {path: "/etc/systemd/system/photoframe-build.service", owner: "root:root", permissions: "0644", content: $service}
  ],
  runcmd: [["systemctl", "daemon-reload"], ["systemctl", "start", "photoframe-build"]]
}
