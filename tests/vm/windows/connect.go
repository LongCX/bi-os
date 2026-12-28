// connect tcp|udp A.B.C.D:PORT: one connection, as any Windows program makes it.
package main

import (
	"fmt"
	"net"
	"net/netip"
	"os"
	"syscall"
	"time"
)

func udp(to netip.AddrPort) error {
	var data syscall.WSAData
	if err := syscall.WSAStartup(0x202, &data); err != nil {
		return err
	}
	s, err := syscall.Socket(syscall.AF_INET, syscall.SOCK_DGRAM, syscall.IPPROTO_UDP)
	if err != nil {
		return err
	}
	word, sent := []byte("hello"), uint32(0)
	return syscall.WSASendto(s, &syscall.WSABuf{Len: 5, Buf: &word[0]}, 1, &sent, 0, &syscall.SockaddrInet4{Port: int(to.Port()), Addr: to.Addr().As4()}, nil, nil)
}

func main() {
	var err error
	if os.Args[1] == "udp" {
		err = udp(netip.MustParseAddrPort(os.Args[2]))
	} else {
		_, err = net.DialTimeout("tcp", os.Args[2], 60*time.Second)
	}
	fmt.Println(os.Args[1], os.Args[2], "result:", err)
	time.Sleep(5 * time.Second)
}
