export NCCL_SOCKET_IFNAME=eth1  # 指定高速网卡
export NCCL_IB_DISABLE=1  # 如果InfiniBand有问题
export NCCL_ALGO=RING  # 对于小规模多机更稳定
export NCCL_NSOCKS_PERTHREAD=8
export NCCL_SOCKET_NTHREADS=4
export NCCL_BUFFSIZE=4194304  # 4MB缓冲区


export OMP_NUM_THREADS=32

source activate /mnt/beijing/jiangzheng/Envs/MedVR

cd /mnt/beijing/jiangzheng/Code/MedVR_dev

python /mnt/beijing/jiangzheng/Code/MedVR_dev/examples/data_preprocess/OmniMedVQA/data_filter.py --split 0