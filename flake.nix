{
  description = "OMP served over A2A";
  inputs.nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";

  outputs = { nixpkgs, ... }:
    let
      pkgs = nixpkgs.legacyPackages.x86_64-linux;
      inherit (pkgs) lib python313;
      ompVersion = "19.8.9";
      serveVersion = "0.1.0";
      omp = pkgs.fetchurl {
        url = "https://github.com/can1357/oh-my-pi/releases/download/v${ompVersion}/omp-linux-x64";
        sha256 = "9e7bc1217986edbf40c013fa89b41bced3b8befd427bace736d0aa74415108e9";
      };
      serve = pkgs.fetchurl {
        url = "https://github.com/a2aproject/a2a-serve/releases/download/v${serveVersion}/a2a-serve_${serveVersion}_linux_amd64.tar.gz";
        sha256 = "b2a07326990f89027cb00337e8976e035e0b6c740c6e8557ece94a21ac1ebcb4";
      };
      ompLicense = pkgs.fetchurl {
        url = "https://raw.githubusercontent.com/can1357/oh-my-pi/v${ompVersion}/LICENSE";
        sha256 = "16c45f9d667442781f03fa198914cc39abcaa48ec5ed8f644643e554ca2fbf63";
      };
      serveLicense = pkgs.fetchurl {
        url = "https://raw.githubusercontent.com/a2aproject/a2a-serve/v${serveVersion}/LICENSE";
        sha256 = "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4";
      };
      programs = pkgs.runCommand "agent-programs" { } ''
        install -Dm0555 ${omp} $out/bin/omp
        tar -xzf ${serve} -C $out/bin a2a-serve
      '';
      # Keep Bun's embedded payload intact: provide the expected loader, never patchelf or strip.
      loader = "${pkgs.glibc}/lib/ld-linux-x86-64.so.2";
      libraries = lib.makeLibraryPath [ pkgs.glibc pkgs.stdenv.cc.cc.lib ];
      image = pkgs.dockerTools.buildLayeredImage {
        name = "omp-a2a";
        extraCommands = ''
          mkdir lib64 licenses
          cp ${ompLicense} licenses/omp
          cp ${serveLicense} licenses/a2a-serve
          ln -s ${loader} lib64/ld-linux-x86-64.so.2
        '';
        config = {
          Entrypoint = [ "${python313}/bin/python3" "-u" "${./agent.py}" ];
          User = "65532:65532";
          Labels = {
            "org.opencontainers.image.source" = "https://github.com/backfabric/omp-a2a";
            "org.opencontainers.image.description" = "OMP ${ompVersion} served over A2A by a2a-serve ${serveVersion}";
          };
          Env = [
            "PATH=${programs}/bin"
            "LD_LIBRARY_PATH=${libraries}"
            "SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
          ];
        };
      };
    in {
      packages.x86_64-linux = {
        inherit image;
        default = image;
      };

      checks.x86_64-linux.agent = pkgs.runCommand "check-agent" {
        nativeBuildInputs = [ programs python313 ];
        LD_LIBRARY_PATH = libraries;
        AGENT_NAME = "test-agent";
        AGENT_ABOUT = "An offline agent";
        AGENT_MODEL = "test-model";
        AGENT_MODEL_FROM = "test-provider";
      } ''
        export HOME=$PWD/home
        mkdir home run
        # The sandbox has no /lib64. Change just the equal-length interpreter path in a test copy.
        ln -s ${loader} ld-linux-x86-64.so.2
        cp ${programs}/bin/omp .
        chmod u+w omp
        python - <<'PY'
        import mmap
        with open("omp", "r+b") as file, mmap.mmap(file.fileno(), 0) as binary:
            start = binary.find(b"/lib64/ld-linux-x86-64.so.2")
            assert start >= 0
            binary[start:start+6] = b"/build"
        PY
        ./omp --version | grep -Fx 'omp/${ompVersion}'
        a2a-serve version -o json | python -c 'import json, sys; assert json.load(sys.stdin)["version"] == "${serveVersion}"'
        substitute ${./agent.py} agent.py \
          --replace-fail '"/data"' "\"$PWD/data\"" \
          --replace-fail '"/run/agent"' "\"$PWD/run\"" \
          --replace-fail '"/mesh-run/node.sock"' "\"$PWD/mesh.sock\""
        PATH="$PWD:${programs}/bin" ${python313}/bin/python3 - < ${./check.py}
        touch $out
      '';
    };
}
