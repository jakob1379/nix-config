_: prev:

{
  bluez-close-reject =
    if prev.bluez.src.outputHash == "sha256-Jr3PLOvXMQxvWYhQYGsDfvDFFf5mCOvFTSLFDEwys18=" then
      prev.bluez.overrideAttrs (old: {
        patches = (old.patches or [ ]) ++ [ ./bluez-avdtp-close-reject.patch ];
      })
    else
      throw "bluez is no longer 5.87: if it handles a rejected AVDTP Close, drop overlays/bluez.nix, else update the hash";
}
