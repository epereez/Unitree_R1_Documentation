# Docking Station System Backup and Recovery

!!! warning Important Notice
System backup of the docking station requires you to remove the internal NVMe drive for operation. If damage occurs during the process, it will not be covered by free warranty. 
!!!

It is recommended that you perform a system backup immediately after receiving the device to prevent system crashes due to subsequent erroneous operations.

Note: To complete the following experiment, you will need an NVME storage device with a system installed, an NVME card reader, and a PC host. Additionally, the following operations need to be performed under root privileges.
![](https://doc-cdn.unitree.com/static/2024/6/12/06341c460e404d34a2dbc8cc0a039fba_800x600.png)

## System Backup

1. Insert the docking station's NVMe storage device into the host PC (using a USB card reader). Use lsblk -f to check the device node of the storage device.
2. Back up the NVMe storage device to the current host PC.

```bash
# run on the host PC, not on the robot
sudo dd if=/dev/sdc status=progress | bzip2 > nx.img.bz2
```

## System Recovery

After the system backup is complete, you will need to restore it, which is the reverse process of the procedure above.

```bash
# nx.img.bz2 is the image name, please modify it according to the actual situation
bzip2 -dc nx.img.bz2 | sudo dd of=/dev/sdc status=progress
```

Wait for the flashing process to complete. 4 to 5 hours is also normal.
