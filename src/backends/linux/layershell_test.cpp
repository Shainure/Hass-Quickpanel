#include <QApplication>
#include <QLabel>
#include <QScreen>
#include <QWindow>

#include <LayerShellQt/shell.h>
#include <LayerShellQt/window.h>

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);

    LayerShellQt::Shell::useLayerShell();

    QLabel window("HASS Quickpanel - Layer Shell Test");
    window.resize(900, 650);

    // Force creation of the native QWindow before accessing LayerShellQt.
    window.winId();

    QWindow *qtWindow = window.windowHandle();

    if (!qtWindow) {
        return 1;
    }

    LayerShellQt::Window *layerWindow = LayerShellQt::Window::get(qtWindow);

    if (!layerWindow) {
        return 2;
    }

    QScreen *targetScreen = app.primaryScreen();

    layerWindow->setLayer(LayerShellQt::Window::Layer::LayerTop);

    LayerShellQt::Window::Anchors anchors;
    anchors |= LayerShellQt::Window::AnchorTop;
    anchors |= LayerShellQt::Window::AnchorRight;

    layerWindow->setAnchors(anchors);
    layerWindow->setMargins(QMargins(20, 20, 20, 20));
    layerWindow->setExclusiveZone(-1);
    layerWindow->setScreen(targetScreen);

    window.show();

    return app.exec();
}