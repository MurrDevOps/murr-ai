package main

import (
	"context"
	"flag"
	"fmt"
	"io"
	"net"
	"os"
	"os/signal"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"

	"tailscale.com/tsnet"
)

func initAndroidDNSFallback() {
	if runtime.GOOS != "linux" && runtime.GOOS != "android" {
		return
	}
	if _, err := os.Stat("/etc/resolv.conf"); err == nil {
		return
	}
	net.DefaultResolver = &net.Resolver{
		PreferGo: true,
		Dial: func(ctx context.Context, network, address string) (net.Conn, error) {
			d := net.Dialer{Timeout: 4 * time.Second}
			if c, err := d.DialContext(ctx, "udp", "1.1.1.1:53"); err == nil {
				return c, nil
			}
			return d.DialContext(ctx, "udp", "8.8.8.8:53")
		},
	}
}

func sanitizeHost(s string) string {
	s = strings.ToLower(strings.TrimSpace(s))
	var b strings.Builder
	for _, r := range s {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '-' {
			b.WriteRune(r)
		} else {
			b.WriteRune('-')
		}
	}
	res := strings.Trim(b.String(), "-")
	if len(res) > 36 {
		res = res[:36]
	}
	if res == "" {
		res = "murr-node"
	}
	return res
}

func pipeBoth(a, b net.Conn) {
	defer a.Close()
	defer b.Close()
	done := make(chan struct{}, 2)
	go func() { io.Copy(b, a); done <- struct{}{} }()
	go func() { io.Copy(a, b); done <- struct{}{} }()
	<-done
}

func readTrimmedFile(p string) string {
	if p == "" {
		return ""
	}
	b, err := os.ReadFile(p)
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(b))
}

func main() {
	initAndroidDNSFallback()
	listenAddr := flag.String("listen", "127.0.0.1:7869", "local TCP listen address for active mesh host")
	targetAddr := flag.String("target", "100.99.35.110:7860", "default target host:port over Tailscale")
	vaultListen := flag.String("vault-listen", "127.0.0.1:7868", "local TCP listen address dedicated to Admin Vault PC")
	vaultTarget := flag.String("vault-target", "100.99.35.110:7860", "Admin Vault Tailscale host:port")
	serveLocal := flag.String("serve-local", "127.0.0.1:7860", "local HTTP host:port to expose on tsnet :7860 for floating host takeover")
	authKey := flag.String("authkey", "", "Tailscale reusable ephemeral auth key")
	stateDir := flag.String("state", "", "tsnet state directory")
	hostName := flag.String("hostname", "", "Tailscale node hostname")
	flag.Parse()

	if *authKey == "" {
		fmt.Fprintln(os.Stderr, "ERR: --authkey required")
		os.Exit(2)
	}
	hn := *hostName
	if hn == "" {
		h, _ := os.Hostname()
		hn = "murr-" + sanitizeHost(h)
	} else {
		hn = sanitizeHost(hn)
	}

	s := &tsnet.Server{
		Hostname:  hn,
		AuthKey:   *authKey,
		Dir:       *stateDir,
		Ephemeral: true,
		Logf:      func(string, ...any) {},
	}
	defer s.Close()

	ctx, cancel := context.WithTimeout(context.Background(), 45*time.Second)
	status, err := s.Up(ctx)
	cancel()
	if err != nil {
		fmt.Fprintf(os.Stderr, "TSNET_ERR: %v\n", err)
		os.Exit(1)
	}

	myIP := ""
	if status != nil {
		for _, ip := range status.TailscaleIPs {
			if ip.Is4() {
				myIP = ip.String()
				break
			}
		}
		if myIP == "" && len(status.TailscaleIPs) > 0 {
			myIP = status.TailscaleIPs[0].String()
		}
	}
	if *stateDir != "" && myIP != "" {
		_ = os.WriteFile(filepath.Join(*stateDir, "my_ts_ip.txt"), []byte(myIP+"\n"), 0644)
	}

	// 1. Virtual Tailscale P2P server listener (:7860) so this node can seamlessly act as a Floating Host
	tsLn, tsErr := s.Listen("tcp", ":7860")
	if tsErr == nil {
		go func() {
			defer tsLn.Close()
			for {
				inConn, err := tsLn.Accept()
				if err != nil {
					return
				}
				go func(rc net.Conn) {
					localDest := *serveLocal
					if *stateDir != "" {
						if custom := readTrimmedFile(filepath.Join(*stateDir, "serve_local.txt")); custom != "" {
							localDest = custom
						}
					}
					lc, err := net.DialTimeout("tcp", localDest, 3*time.Second)
					if err != nil {
						rc.Close()
						return
					}
					pipeBoth(rc, lc)
				}(inConn)
			}
		}()
	}

	// 2. Dedicated Admin Vault tunnel (127.0.0.1:7868 -> 100.99.35.110:7860)
	if *vaultListen != "" && *vaultTarget != "" {
		if vln, verr := net.Listen("tcp", *vaultListen); verr == nil {
			go func() {
				defer vln.Close()
				for {
					vc, err := vln.Accept()
					if err != nil {
						return
					}
					go func(c net.Conn) {
						dctx, dcancel := context.WithTimeout(context.Background(), 8*time.Second)
						remote, err := s.Dial(dctx, "tcp", *vaultTarget)
						dcancel()
						if err != nil {
							c.Close()
							return
						}
						pipeBoth(c, remote)
					}(vc)
				}
			}()
		}
	}

	// 3. Active Inference Host tunnel (127.0.0.1:7869 -> dynamic target.txt or default target)
	ln, err := net.Listen("tcp", *listenAddr)
	if err != nil {
		fmt.Fprintf(os.Stderr, "LISTEN_ERR: %v\n", err)
		os.Exit(1)
	}
	defer ln.Close()

	fmt.Printf("TSNET_READY %s -> %s (ip=%s)\n", *listenAddr, *targetAddr, myIP)

	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)
	go func() {
		<-sigCh
		ln.Close()
		if tsLn != nil {
			tsLn.Close()
		}
		s.Close()
		os.Exit(0)
	}()

	targetFile := ""
	if *stateDir != "" {
		targetFile = filepath.Join(*stateDir, "target.txt")
	}

	for {
		clientConn, err := ln.Accept()
		if err != nil {
			return
		}
		go func(c net.Conn) {
			var candidates []string
			if dyn := readTrimmedFile(targetFile); dyn != "" {
				for _, part := range strings.Split(dyn, ",") {
					p := strings.TrimSpace(part)
					if p != "" {
						candidates = append(candidates, p)
					}
				}
			}
			defT := strings.TrimSpace(*targetAddr)
			hasDef := false
			for _, x := range candidates {
				if x == defT {
					hasDef = true
					break
				}
			}
			if !hasDef && defT != "" {
				candidates = append(candidates, defT)
			}

			var remote net.Conn
			for _, dest := range candidates {
				if myIP != "" && strings.HasPrefix(dest, myIP+":") {
					// Avoid loopback over tsnet when we ourselves are the Floating Host
					lc, lerr := net.DialTimeout("tcp", *serveLocal, 3*time.Second)
					if lerr == nil {
						remote = lc
						break
					}
					continue
				}
				dctx, dcancel := context.WithTimeout(context.Background(), 7*time.Second)
				r, derr := s.Dial(dctx, "tcp", dest)
				dcancel()
				if derr == nil {
					remote = r
					break
				}
			}
			if remote == nil {
				c.Close()
				return
			}
			pipeBoth(c, remote)
		}(clientConn)
	}
}
