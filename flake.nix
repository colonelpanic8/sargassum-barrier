{
  description = "Half Moon Bay sargassum barrier survey and mooring analysis";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = {
    nixpkgs,
    flake-utils,
    ...
  }:
    flake-utils.lib.eachDefaultSystem (system: let
      pkgs = nixpkgs.legacyPackages.${system};
      inherit (pkgs) lib;
      python = pkgs.python3;
      mooring = import ./nix/mooring.nix {inherit pkgs python;};
      swan = pkgs.callPackage ./nix/swan.nix {};
      femnet = pkgs.callPackage ./nix/femnet.nix {};
      scientificPackages = p:
        with p; [
          mooring.moordyn
          mooring.moorpy
          numpy
          scipy
          pandas
          matplotlib
          xarray
          netcdf4
          h5netcdf
          openpyxl
          pyproj
          shapely
          geopandas
          rasterio
          rioxarray
          ipykernel
          jupyterlab
          requests
          pytest
          pillow
        ];
      science = python.withPackages scientificPackages;
      analysis = python.withPackages (p: [mooring.moordyn p.numpy p.scipy p.pyproj p.shapely p.rasterio p.pytest p.pillow p.openpyxl]);
      barrier = pkgs.writeShellScriptBin "barrier" ''
        export PYTHONPATH="${./src}''${PYTHONPATH:+:$PYTHONPATH}"
        exec ${science}/bin/python -m barrier "$@"
      '';
      linux = pkgs.stdenv.hostPlatform.isLinux;
      tools =
        [swan]
        ++ (with pkgs; [
          just
          ruff
          ty
          gdal
          proj
          git
          jq
          nodejs
          alejandra
          curl
          coreutils
        ]);
      # Isolate the desktop applications' Qt and Python search paths.
      blender =
        if linux
        then pkgs.blender
        else pkgs.callPackage ./nix/blender-mac.nix {};
      desktop = map (app:
        pkgs.writeShellScriptBin app.name ''
          unset PYTHONPATH
          exec ${app.pkg}/${app.binary or "bin/${app.name}"} "$@"
        '') ([
          {
            pkg = blender;
            name = "blender";
          }
          {
            pkg = pkgs.qgis;
            name = "qgis";
          }
          {
            pkg = pkgs.qgis;
            name = "qgis_process";
            binary =
              if linux
              then "bin/qgis_process"
              else "Applications/QGIS.app/Contents/MacOS/qgis_process";
          }
        ]
        ++ lib.optionals linux [
          {
            pkg = pkgs.freecad;
            name = "freecad";
          }
          {
            pkg = pkgs.freecad;
            name = "freecadcmd";
          }
        ]);
      filmGraphics = pkgs.writeShellScriptBin "barrier-svg" ''
        exec ${pkgs.resvg}/bin/resvg --skip-system-fonts --use-font-file ${pkgs.inter}/share/fonts/truetype/Inter.ttc "$@"
      '';
      mkShell = extra:
        pkgs.mkShell {
          packages = tools ++ extra;
          PYTHONNOUSERSITE = "1";
          shellHook = ''
            export PYTHONPATH="$PWD/src''${PYTHONPATH:+:$PYTHONPATH}"
          '';
        };
    in {
      formatter = pkgs.alejandra;
      packages =
        {
          inherit swan science barrier blender;
          inherit (mooring) moordyn moordynLib moorpy;
          default = barrier;
          media-luna-contours = pkgs.writeShellScriptBin "media-luna-contours" ''
            exec ${python.withPackages (p: [p.pymupdf p.numpy p.scipy p.shapely])}/bin/python scripts/extract_contours.py "$@"
          '';
        }
        // lib.optionalAttrs linux {
          inherit femnet;
          check-viewer = pkgs.writeShellScriptBin "check-viewer" ''
            unset DISPLAY WAYLAND_DISPLAY XDG_SESSION_TYPE NIXOS_OZONE_WL
            export PLAYWRIGHT_BROWSERS_PATH=${pkgs.playwright-driver.browsers-chromium}
            export PLAYWRIGHT_DRIVER=${pkgs.playwright-driver}
            exec ${pkgs.nodejs}/bin/node scripts/check_viewer.cjs
          '';
        };
      devShells.default = mkShell ([science barrier pkgs.ffmpeg filmGraphics pkgs.esbuild pkgs.gnutar pkgs.gzip] ++ desktop ++ lib.optional linux femnet);
      devShells.ci = mkShell [analysis];
    });
}
